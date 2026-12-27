const assert=require('node:assert/strict')
const path=require('node:path')
const {chromium}=require('playwright-core')

async function run(){
  const browser=await chromium.launch({channel:'msedge',headless:true})
  const page=await browser.newPage({locale:'zh-CN',viewport:{width:1440,height:950}})
  page.setDefaultTimeout(9000)
  const errors=[],requests=[]
  page.on('pageerror',e=>{console.error(e.stack);errors.push(e.message)})
  page.on('request',r=>{if(r.method()==='POST')requests.push(r.postDataJSON().op)})
  const click=act=>page.locator(`[data-act="${act}"]:visible`).first().click()
  const shot=name=>page.screenshot({path:path.join(process.env.UI_SCREENSHOTS,'gallery-'+name+'.png'),animations:'disabled'})
  const ready=()=>page.waitForFunction(()=>document.querySelector('#largePhoto')?.dataset.ready==='true')
  const key=k=>page.keyboard.press(k)
  const close=async()=>{await key('Escape');await page.waitForFunction(()=>!viewerRoot&&!document.querySelector('dialog').open)}
  try{
    await page.goto(process.env.TEST_URL)
    await page.locator('[data-nav=gallery]').click()
    await page.waitForSelector('#virtualPane img')
    await page.waitForFunction(()=>document.querySelectorAll('#virtualPane img').length>=15)
    await click('galleryTools')
    await click('mediaJobOpen')
    await click('mediaJobQuick')
    await page.waitForFunction(()=>mediaJobResult?.status==='complete')
    assert.deepEqual(await page.evaluate(()=>[mediaJobResult.done,mediaJobResult.totalIssues]),[61,0])
    await close()
    await click('galleryTools')
    await click('lensDay')
    await page.locator('#selectionBar [data-act=newCollection]').click()
    await page.fill('#collectionName','海岸日落')
    await page.press('#collectionName','Enter')
    await page.locator('[data-act=exportCollection]').waitFor()
    await page.locator('.album-cover img').first().waitFor()
    assert.equal(await page.evaluate(()=>photoRows.length),5)
    await click('collectionTab')
    await page.waitForFunction(()=>photoRows.length===61&&document.querySelectorAll('#virtualPane img').length>=15)
    await page.locator('.local-library').screenshot({path:path.join(process.env.UI_SCREENSHOTS,'gallery-days.png'),animations:'disabled'})
    await page.locator('[data-act=photo]').first().focus()
    await key('ArrowDown')
    assert.equal(await page.evaluate(()=>document.activeElement.dataset.i),'5')
    await key('ArrowUp')
    assert.equal(await page.evaluate(()=>document.activeElement.dataset.i),'0')
    assert.equal(await page.evaluate(()=>photoRows.length),61)
    await click('lensDay')
    assert.equal(await page.evaluate(()=>picked.size),5)
    await click('lensDay')
    assert.equal(await page.evaluate(()=>picked.size),0)
    await page.fill('#lensDate','2025-06-18')
    await page.waitForFunction(()=>document.activeElement.dataset.i==='35'&&document.querySelector('#virtualPane').scrollTop>0)
    assert.equal(await page.evaluate(()=>photoRows.length),61)
    await page.locator('[data-act=lensLayout][data-i="2"]').click()
    assert.equal(await page.locator('#photos').getAttribute('data-layout'),'2')
    await page.locator('[data-act=lensType][data-type=photos]').click()
    await page.locator('[data-act=lensLayout][data-i="1"]').click()
    await page.waitForFunction(()=>photoRows.length===60&&document.querySelectorAll('#virtualPane img').length>=24)
    await shot('wall')
    await click('photo')
    await ready()
    await page.waitForFunction(()=>photoIndex===0&&previewRows.slice(0,3).every(id=>nearby.get(cacheKey(id))?.image))
    await shot('stage')
    assert.equal(requests.filter(op=>op==='exif'||op==='detailImage').length,0)
    const timings=await page.evaluate(async()=>{
      const root=viewerRoot,values=[]
      for(let n=0;n<40;n++){
        const delta=n%2===0?1:-1,expected=previewRows[photoIndex+delta]
        const start=performance.now()
        document.body.dispatchEvent(new KeyboardEvent('keydown',{key:delta>0?'ArrowRight':'ArrowLeft',bubbles:true}))
        if(root!==viewerRoot||!$('#largePhoto[data-ready=true]')||
           $('#largePhoto img').alt!==album.items[expected][0])throw Error('Stale or blank warmed frame')
        await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))
        values.push(performance.now()-start)
      }
      return values.sort((a,b)=>a-b)
    })
    console.log('40 warmed switches incl. two frame boundaries p50/p95 ms',timings[19].toFixed(1),timings[37].toFixed(1))
    const fresh=await page.evaluate(async()=>{
      const values=[]
      for(let n=4;n<16;n++){
        const start=performance.now()
        if(nearby.has(cacheKey(previewRows[n])))throw Error('Expected an uncached large preview')
        lightbox(n)
        const box=$('#largePhoto')
        while(!box.dataset.ready&&performance.now()-start<5000)await new Promise(r=>requestAnimationFrame(r))
        if(box.dataset.ready!=='true'||box.querySelector('img').alt!==album.items[previewRows[n]][0])throw Error('Unexpected fresh frame')
        values.push(performance.now()-start)
      }
      return values.sort((a,b)=>a-b)
    })
    console.log('12 new HD previews including decode p50/max ms',fresh[5].toFixed(1),fresh.at(-1).toFixed(1))
    await page.evaluate(()=>{
      for(let n=0;n<32;n++)lightbox(n+1)
      for(let n=0;n<15;n++)lightbox(31-n)
    })
    await ready()
    assert.equal(await page.evaluate(()=>photoIndex),17)
    assert.match(await page.locator('#largePhoto img').getAttribute('alt'),/IMG_0017.jpg/)
    assert.ok(await page.evaluate(()=>nearby.size<=5&&decoding<=2))
    await page.evaluate(async()=>{
      // Delay an old response until another photo has finished drawing.
      const real=call
      let release,started
      const waiting=new Promise(r=>{release=r})
      const opened=new Promise(r=>{started=r})
      call=async (op,data)=>{
        if(op==='photoBlob'&&data.large&&data.index===previewRows[41]){
          started()
          await waiting
        }
        return real(op,data)
      }
      try{
        lightbox(41)
        await opened
        lightbox(17)
        await nearby.get(cacheKey(previewRows[17])).promise
        const old=nearby.get(cacheKey(previewRows[41])).promise
        release()
        await old
        if(!$('#largePhoto img')?.alt.endsWith('IMG_0017.jpg'))throw Error('Late preview won the race')
      }finally{release();call=real}
    })
    await key('p')
    await key('f')
    await page.waitForFunction(()=>markOf(previewRows[photoIndex]).star&&!starSaving)
    assert.equal(await page.evaluate(()=>picked.size),1)
    await key('i')
    await page.locator('#exif summary').click()
    await page.waitForSelector('#exif .entry')
    await shot('details')
    assert.equal(requests.filter(op=>op==='exif').length,1)
    await key('i')
    await key('h')
    assert.equal(await page.locator('#film').isVisible(),false)
    await key('h')
    await key('z')
    await page.waitForFunction(()=>document.querySelector('#zoomLevel')?.textContent==='100%')
    await key('ArrowRight')
    await ready()
    await page.waitForFunction(()=>document.querySelector('#largePhoto img').alt.endsWith('IMG_0018.jpg'))
    assert.equal(await page.locator('#zoomLevel').innerText(),'1.0×')
    await click('lensShow')
    await page.waitForFunction(()=>photoIndex===19)
    await click('lensShow')
    await close()
    await page.locator('[data-type=star]').click()
    await page.waitForFunction(()=>photoRows.length===1)
    assert.equal(await page.evaluate(()=>album.items[photoRows[0]][0]),'DCIM/Camera/IMG_0017.jpg')
    await page.locator('[data-type=""]').click()
    await page.fill('#lensDate','2024-03-10')
    await page.locator('[data-act=photo][title$=".webm"]').click()
    await ready()
    await shot('video')
    await page.selectOption('#lensSpeed','1.5')
    assert.equal(await page.locator('video').evaluate(v=>v.playbackRate),1.5)
    await page.evaluate(()=>{window.savedVideo=$('#largePhoto video');return savedVideo.play()})
    await click('backPhoto')
    await ready()
    assert.ok(await page.evaluate(()=>savedVideo.paused&&!savedVideo.hasAttribute('src')&&!$('.seek-line')))
    await close()
    await click('pickNone')
    await page.waitForFunction(()=>!album.studio.draft.length)
    await page.reload()
    await page.locator('[data-nav=gallery]').click()
    await page.waitForSelector('#virtualPane img')
    assert.ok(await page.evaluate(()=>Object.values(album.studio.marks).some(m=>m.star)))
    assert.ok(await page.evaluate(()=>album.collections.some(c=>c.title==='海岸日落'&&c.rows.length===5&&c.missing.length===0)))
    // Scale only the presentation data. Every thumbnail still comes from the
    // real local API and one of the 60 test files, with no persisted fake rows.
    const metrics=await page.evaluate(async()=>{
      const base=album.items.filter(r=>r[0].endsWith('.jpg'))
      const ids=base.map(r=>album.items.indexOf(r))
      const realCall=call
      call=(op,data)=>op==='photoBlob'?realCall(op,{...data,index:ids[data.index%ids.length]}):realCall(op,data)
      const size=50000
      album.items=Array.from({length:size},(_,n)=>[
        'DCIM/'+n+'.jpg',base[n%ids.length][1],new Date(Date.UTC(2026,11,31)-n*3600000).toISOString().slice(0,19),true])
      album.kinds=Array(size).fill('照片')
      album.origins=Array(size).fill('DCIM')
      photoRangeKey=''
      photoFilter=photoQ=photoMonth=''
      photoOrder='new'
      virtualMode=true
      libraryLayout=0
      const t=performance.now()
      drawPhotos()
      const pane=$('#virtualPane')
      const frame=()=>new Promise(r=>requestAnimationFrame(r))
      await frame()
      await frame()
      const render=performance.now()-t
      let maxTiles=0
      for(let j=0;j<=60;j++){
        pane.scrollTop=(pane.scrollHeight-pane.clientHeight)*j/60
        await frame()
        maxTiles=Math.max(maxTiles,pane.querySelectorAll('.photo-tile').length)
      }
      await frame()
      await frame()
      const bottom=pane.querySelector('[data-act=photo][data-i="49999"]')
      return {renderMs:Math.round(render),maxTiles,bottom:!!bottom,lastStart:photoStart,
        retained:thumbMemory.size,rows:photoRows.length,active:tileReads}
    })
    console.log('Virtual timeline',JSON.stringify(metrics))
    assert.equal(metrics.rows,50000)
    assert.ok(metrics.bottom&&metrics.lastStart>49000&&metrics.maxTiles<100&&metrics.retained<=160&&metrics.active<=2)
    await page.waitForSelector('[data-act=photo][data-i="49999"] img')
    assert.deepEqual(errors,[])
  }catch(e){
    await shot('failure')
    throw e
  }finally{
    await browser.close()
  }
}
run().catch(e=>{console.error(e);process.exitCode=1})
