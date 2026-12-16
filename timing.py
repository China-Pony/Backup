"""Estimates for the whole delta, including the selected verification passes."""
import hashlib
import json
import math
import os


# Planning assumptions only: MB/s and extra seconds per file. A stage includes
# one setup/flush allowance per pack, even when the files have no payload.
BASE = {'write': (60, .002), 'read': (125, .0004), 'resume': (125, 0),
        'hash': (100, .0006), 'phone': (160, .002), 'local': (110, .001),
        'copy': (30, .004), 'rename': (65, .002)}
STAGES = {'fast': ('write',), 'disk': ('write', 'read'),
          'original': ('write', 'hash', 'phone'),
          'files-fast': ('write', 'read'), 'files-disk': ('write', 'read', 'local'),
          'files-original': ('write', 'hash', 'local', 'phone')}


def cost(stage, size, files, packs=1):
    rate, per_file = BASE[stage]
    return size / (rate * 1e6) + files * per_file + packs * .5


def preview(size, count, packs, mode, factors, partial=None, local_work=()):
    if not count and not local_work:
        return None
    stages = STAGES[mode]
    if partial:
        size -= partial['size']
        count -= partial['files']
        packs -= 1
    seconds = sum(cost(s, size, count, packs) * factors.get(s, 1) for s in stages)
    seconds += sum(cost(s,n,k)*factors.get(s,1) for s,n,k in local_work)
    if partial:
        if mode.startswith('files-'):
            seconds += cost('local', partial['size'], partial['files']) * factors.get('local', 1)
        for s, work in resume_costs(partial['size'], partial['files'], partial['saved'], partial['ready']).items():
            seconds += work * factors.get(s, 1)
    # A planning range, not a statistical confidence interval.
    return dict(low=seconds * .8, high=seconds * 1.35,
                calibrated=any(s in factors for s in stages))


def resume_costs(size, files, saved, ready):
    work = {s: cost(s, size, files) for s in ('hash', 'phone')}
    if not ready:
        work['resume'] = cost('resume', saved, 0)
        work['write'] = cost('write', max(0, size-saved), files)
    return work


class Profile:
    """Optional local calibration for the last phone and destination volume."""
    def __init__(self, path, device, anchor):
        self.path = path
        self.key = None
        self.factors = {}
        try:
            volume = os.stat(anchor).st_dev
            if not volume:
                return
            self.key = hashlib.sha256(f'{device}:{volume}'.encode()).hexdigest()
            data = json.loads(path.read_text(encoding='utf8'))
            if isinstance(data, dict) and data.get('key') == self.key:
                self.factors = {s: data[s] for s in BASE
                                if type(data.get(s)) in (float, int) and .01 <= data[s] <= 100}
        except (OSError, ValueError, RecursionError):
            pass

    def learn(self, samples):
        # Never let a small delta or a failed settings write spoil a backup.
        updates = {s: elapsed / predicted for s, (predicted, elapsed) in samples.items()
                   if predicted >= 3 and elapsed >= 1 and .01 <= elapsed / predicted <= 100}
        if not updates or not self.key:
            return
        self.factors.update(updates)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(dict(key=self.key, **self.factors)), encoding='utf8')
            tmp.replace(self.path)
        except OSError:
            pass


class BackupTimer:
    """Accumulate timing per pass across packs, independent of UI polling."""
    def __init__(self, batches, mode, factors, resume_bytes=0, ready=False, local_work=()):
        self.factors = dict(factors)
        self.batches = [{s: cost(s, *batch) for s in STAGES[mode]} for batch in batches]
        if resume_bytes:
            self.batches[0] = resume_costs(*batches[0], resume_bytes, ready)
            if mode.startswith('files-'):
                self.batches[0]['local'] = cost('local', *batches[0])
        self.batches.extend({s:cost(s,n,k)} for s,n,k in local_work)
        self.total = {}
        for batch in self.batches:
            for s, seconds in batch.items():
                self.total[s] = self.total.get(s, 0) + seconds
        self.samples = {s: (0., 0.) for s in self.total}
        self.stage = None

    def finish_phase(self, now):
        if self.stage:
            work, elapsed = self.samples[self.stage]
            self.samples[self.stage] = work + self.work, elapsed + now - self.start
            self.stage = None

    def begin(self, stage, index, size, now):
        self.finish_phase(now)
        self.stage = stage
        self.work = self.batches[index - 1][stage]
        self.start = self.last = now
        self.size, self.done = size, 0

    def advance(self, done, now):
        if done > self.done:
            self.done, self.last = done, now

    def remaining(self, now):
        seconds = 0.
        for stage, total in self.total.items():
            work, elapsed = self.samples[stage]
            prior = self.factors.get(stage, 1.)
            left = max(0., total - work)
            if stage == self.stage:
                age = now - self.start
                if self.size:
                    if now - self.last > 12:
                        return None  # Waiting for data or a flush, no dependable ETA.
                    # TAR padding can put the received count above the payload.
                    fraction = min(1., self.done / self.size)
                    left -= self.work * fraction
                    if self.last - self.start >= 2 and fraction > 0:
                        work += self.work * fraction
                        elapsed += self.last - self.start
                else:
                    # The phone returns the batch of digests together.
                    expected = self.work * (elapsed + 5 * prior) / (work + 5)
                    if age >= expected:
                        return None
                    seconds += max(0., expected - age)
                    left -= self.work
            # Five seconds of prior weight keeps the first USB buffers from
            # producing a wildly optimistic prediction for every future pack.
            seconds += max(0., left) * (elapsed + 5 * prior) / (work + 5)
        return max(1, math.ceil(seconds))
