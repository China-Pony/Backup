# Backup for Android

[简体中文](README.md) · [Windows x64 releases](https://github.com/China-Pony/Backup/releases/latest)

Back up photos, videos and associated files to a Windows folder. Original bytes and embedded metadata are preserved. No account or cloud upload is required.

Press **Ctrl + K** to find a page or tool. In the gallery, hold **Shift** while checking a second thumbnail to select a range. In the viewer, use **← / →** to browse, **P** to toggle selection and **Z** to switch between fit and 100% zoom.

## Gallery tools in v3.12.0

Use **Preview cache** to store encrypted previews on a local SSD. Fill missing previews or video covers in the background. To resume after restarting, use the same size again. Automatic generation after a backup is optional. **Media health** identifies empty, zero-filled, changed, missing or unrecognized items. The deep check also attempts photo and video previews. It does not replace a full integrity check.

Fast scrolling drops stale requests. Large sequential JPEGs and non-interlaced PNGs can display the visible region at higher resolution. The first large UHD video may take a little longer to prepare as the decoder warms up.

## Quick start

1. Install the per-user setup package or extract the portable ZIP to a writable folder. Check the download against SHA256SUMS.txt. Both builds are unsigned.
2. Launch Backup. Go to **设置中心 → Language → English**. Navigation and primary controls are bilingual. Some detailed prompts, system errors and historical records remain in Chinese.
3. Set up Google Platform Tools, connect one phone over USB, enable USB debugging and approve your computer. Only readable shared storage is available. Download cloud-only originals before scanning.
4. Select phone folders and a dedicated destination. Scan, review the changes and start the backup. Keep the phone connected until verification finishes. If interrupted, reconnect the same device and scan again.

## Browsing large libraries

Phone Albums and Statistics open from the backup index or a dated snapshot. Use **读取手机相册** to read current phone media or **刷新统计** to check both the phone and disk. A restore check searches other folders for moved files only when it finds missing candidates. You can disable automatic checking in Settings or on the restore page. Reopening a page never authorizes a write.

## Using different Android phones

Connect one device at a time. Backup checks shared storage and available ADB commands, then shows the scan, transfer, verification and resume methods under Phone management. Slower methods can re-read the original when the device lacks a command. Album discovery uses readable folders and Android MediaStore labels, including dedicated handling for Xiaomi personal albums. Earlier hardware tests used a Xiaomi 14 Pro. The performance tests for this version use a simulated phone. Other brand detection tests use simulated properties.

Choose a dedicated folder for each device. Loading a profile on reconnect is opt-in and can restore an authorized append-only schedule. You can disable a saved schedule while the phone is offline. Check for missed media to include files directly in the internal storage root without selecting its subfolders.

## Multiple drives

Register backups of the same phone in **备份工具 → 多盘同步中心**. Preview changes before distributing current originals or merging independent additions. Existing recycle bins and legacy archives still use full migration. A manual append backup can send each committed batch to other drives in parallel. Optional staging supports Windows account protection. Pending batches stay in the queue until verified.

Album edits require separate manual selection, preview and confirmation. Catalogue snapshots contain unencrypted paths. Use the safety report to inspect redundancy and preview repairs. Partial scans reuse earlier checks. Periodically run a full read-back.

## Restore to phone

Connect the original Android device and open **Restore to phone**. Review files missing from their original paths, possible moves and trash entries. Preview photos and videos, select any companion files, then review and explicitly confirm the list. The app checks SHA-256 and available space, creates missing folders, preserves existing files and attempts to restore modification times. After an interruption, check again and reselect unfinished items. Existing files with the same path and size are normally skipped without a hash check. Private app data, gallery favorites and cloud-only media are outside the scope of file recovery.

## Background operation

Backup uses a WebView2 window when available and falls back to your browser. Pausing the page no longer expires the local service. After a worker crash, review schedules before resuming them in the recovered session. Scan again to resume interrupted transfers. Preserve the `window`, `_internal` and `.local` folders. Gallery filters and the last view are stored locally in plain text in `.local/window.json`.

## Phone albums

Open **Phone albums → Scan phone albums** to index local media and Android favorites in the selected backup folders. Check one or more folders and preview the changes. A one-time mirror applies only to the selected trees. Append mode keeps older files. The operation never writes back to the phone. Protected galleries, cloud-only media and custom cover order may be unavailable. Offline indexes in `.local/mobile-*.json` contain unencrypted relative paths and favorite flags. Keep these files private.

## Personal albums

The gallery opens as a continuous timeline. Jump to a date, select a day or switch to a compact grid or detail view. The viewer preloads adjacent images and loads native pixels when you zoom. Press **F** for favorites, **I** for file details, **H** to hide the bottom bar and **Esc** to return. Use Gallery tools for quick pages, preview caching or capture dates. Video controls include playback speed and ten-second skips.

Open the gallery with your backup selected. Inspect thumbnails, zoom and pan photos at full resolution or play a video, then select items across pages. Create an album or add to an existing one. Removing items or deleting an album changes only the local references in `.local/albums.sqlite3`. Keep this file when upgrading.

Export the entire album to a new folder outside the backup. Choose a flat folder or keep the original phone paths. Each copy is checked against the original SHA-256. Exports preserve embedded metadata, including location if present. Resolve missing references before exporting. A virtual album does not protect a file from future mirror operations.

## What happens when files change?

**Keep deleted files** retains copies when originals disappear from your phone. **Mirror** moves extra managed files within the selected scope to a separate recycle bin after confirmation. Both preserve the phone folder layout. Never clear the bin until you have checked your other copies.

Use a second physical disk for redundancy. A snapshot of the file index cannot replace missing files. Keep hidden control files and the original directory structure intact. Use Tools to check content, migrate or restore. The app never asks to delete files on your phone.

Update checks are optional. The installed build can launch the installer after confirmation and SHA-256 verification. Portable builds download a verified ZIP. Preserve .local and platform-tools when migrating. The offline diagnostic export contains no paths or device serials.

[Development](DEVELOPMENT.md) · [License](LICENSE) · [Report an issue](https://github.com/China-Pony/Backup/issues)

## Wireless, NAS and encrypted copies

Use Android wireless debugging on a trusted private network. Pair with the six-digit code and pairing port, then connect to the separate connection port. Switch back to USB and disable wireless debugging when done. Only local IPv4 addresses are supported.

Map an SMB share to a Windows drive letter first. Choose the mapped drive in the destination picker. The share must support byte locks, durable writes and same-volume renames. SMART-based automatic jobs are disabled on mapped drives.

Encrypted copies are additional, versioned copies of indexed originals. Select a separate folder under Tools, enter a unique passphrase of at least 12 characters, and save. Verify the snapshot and restore to a new folder before relying on it. Losing the passphrase or vault-v1 header makes recovery impossible. Keep an independent copy.

## Data integrity update

Version 2.1.1 adds Windows extended paths for staged media and restored files, warns about long names during preview, and includes HEIC and DNG decoders. Keep the original backup directory and scan again to reuse a verified checkpoint.

Upgrade to v2.0.1 or later before resuming interrupted jobs, clearing history or migrating. Keep the original backup and hidden files. Run a full audit and test a restore before retiring any copy. The strict phone comparison now checks existing content even if the timestamp and size have not changed. Faster modes still screen by metadata. See the [review and test report](docs/data-integrity-review.md).
