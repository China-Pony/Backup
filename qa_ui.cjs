// Optional Edge check. Run via qa_ui.py with playwright-core on NODE_PATH.
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require('playwright-core')

async function check() {
  const browser = await chromium.launch({channel:'msedge', headless:true})
  try {
    const page = await browser.newPage({locale:'zh-CN'})
    const errors = []
    page.on('pageerror',e=>errors.push(e.message))
    page.setDefaultTimeout(8000)
    await page.goto(process.env.TEST_URL)
    const shot = name=>page.screenshot({
      path:path.join(process.env.UI_SCREENSHOTS,name+'.png'),fullPage:true
    })
    const click = act=>page.locator('[data-act="'+act+'"]:visible').first().click()
    const layout = async label=>{
      const overflow=await page.evaluate(()=>{
        const selectors='html,dialog[open],.panel,.headline,.alert,.copy,.setting,.entry,.toolsRow,.searchbar,.mode-options,.actions,#dialogBody,.metrics,.stat-cards'
        return [...document.querySelectorAll(selectors)]
          .filter(el=>el.clientWidth && el.scrollWidth>el.clientWidth+2)
          .map(el=>[el.className||el.tagName,el.clientWidth,el.scrollWidth])
      })
      assert.deepEqual(overflow,[],label+' exceeds viewport '+JSON.stringify(overflow))
    }
    const modals = {
      home:['choose','destination','checks','autoSettings'],
      phone:['wirelessPanel'],
      tools:['vaultPanel','policyPanel','rescuePanel','tasks','prefs','health','auditPanel','spaceOptions','original','versions']
    }
    await page.locator('[data-act=scan]').first().waitFor()
    for (const width of [320,375,768,820,1024,1440]) {
      await page.setViewportSize({width,height:width>1024?960:800})
      for (const view of ['home','phone','search','history','tools','stats','gallery','settings']) {
        if(width<=800) await page.locator('#menu').click()
        await page.locator('[data-nav='+view+']').click()
        await page.locator('#page[data-view='+view+']').waitFor()
        if(view==='stats') await page.locator('#chartKey').waitFor()
        if(view==='gallery') await page.waitForFunction(()=>document.querySelector('.photo-box') &&
          ![...document.querySelectorAll('.photo-box')].some(el=>el.textContent==='加载中'))
        await layout(width+view)
        if(width===1440 || (width===375 && view==='home')) await shot(view+width)
        if(width===375) for (const act of modals[view]||[]) {
          await click(act)
          await page.locator('dialog[open]').waitFor()
          if(act==='destination') await page.locator('.pc-summary').waitFor()
          if(act==='health') await page.locator('.health-row').first().waitFor()
          await layout(act)
          await page.keyboard.press('Escape')
          await page.locator('dialog').waitFor({state:'hidden'})
        }
      }
    }
    await page.locator('[data-nav=tools]').click()
    await click('rescuePanel')
    await click('resCheck')
    await page.locator('dialog [data-act=applyRescue]').waitFor()
    await layout('rescue preview')
    await click('close')
    await click('policyPanel')
    await click('rulesPanel')
    await page.fill('#patterns','*.webm')
    await click('ruleTest')
    await page.locator('dialog [data-act=editRules]').waitFor()
    assert.match(await page.locator('#detailRows').innerText(),/test.webm/)
    await click('editRules')
    assert.equal(await page.inputValue('#patterns'),'*.webm')
    await click('close')
    await page.locator('[data-nav=gallery]').click()
    await click('timeline')
    await click('timeline')
    await page.selectOption('#photoFilter','videos')
    await click('photo')
    await page.waitForFunction(()=>document.querySelector('video')?.readyState>=1)
    await page.evaluate(async()=>{
      const video=document.querySelector('video')
      await video.play()
      video.currentTime=.3
    })
    await page.waitForFunction(()=>document.querySelector('video')?.currentTime>.35)
    await click('close')
    await click('similar')
    await click('showSimilar')
    await click('photo')
    await page.locator('#exif summary').click()
    await page.locator('#exif .entry').first().waitFor()
    await layout('photo details')
    await click('close')
    await page.locator('[data-nav=settings]').click()
    await page.selectOption('#language','en')
    await page.locator('html[lang=en]').waitFor()
    await page.locator('[data-nav=settings]').click()
    await page.locator('#language').waitFor()
    assert.equal(await page.locator('h1').innerText(),'Settings')
    const diagnostic=page.waitForEvent('download')
    await click('diagnostics')
    assert.equal((await diagnostic).suggestedFilename(),'Backup-diagnostics.json')
    await page.selectOption('#language','zh')
    await page.locator('html[lang="zh-CN"]').waitFor()
    await page.locator('[data-nav=settings]').click()
    await page.selectOption('#theme','dark')
    await page.locator('html.dark').waitFor()
    await layout('dark theme')
    await click('wizard')
    await page.locator('dialog [data-act=wizard]').last().click()
    await page.locator('dialog [data-act=wizard]').last().click()
    await page.locator('dialog [data-act=finishWizard]').click()
    await page.selectOption('#theme','light')
    await page.locator('html:not(.dark)').waitFor()
    await page.locator('[data-nav=home]').click()
    await click('scan')
    await page.locator('#shutdown').waitFor()
    await shot('preview')
    await click('details')
    await page.locator('#detailRows').waitFor()
    await layout('changes')
    await click('close')
    await page.locator('#shutdown').check()
    await click('backup')
    await page.locator('[data-act=approvePower]').waitFor()
    await click('close')
    await page.locator('#shutdown').uncheck()
    await click('backup')
    await page.locator('.alert.success').waitFor()
    assert.equal(await page.locator('#power button').count(),0)
    await click('mirror')
    await click('scan')
    await page.locator('.preview [data-act=backup]').waitFor()
    await click('backup')
    await page.locator('[data-act=confirmMirror]').waitFor()
    assert.match(await page.locator('.diff-paths').innerText(),/雪.jpg/)
    await layout('mirror')
    await shot('mirror')
    await click('close')
    // Render only. Stop polling so the server cannot overwrite the fixtures.
    await page.evaluate(()=>{
      clearTimeout(pollTimer)
      serial++
      state.preview=null
      state.job=null
      state.storage.free=4e9
      state.volumeNotice='模拟风险提示，请核对硬盘状态。'
      state.phone={}
      state.connection='offline'
      paint()
    })
    await page.locator('#disk progress.low').waitFor()
    await page.locator('.alert.warning').waitFor()
    await page.locator('.hero [data-act=guide]').click()
    await layout('guide')
    await click('close')
    await shot('offline')
    await page.evaluate(()=>{
      state.connection='interrupted'
      state.busy=true
      state.job={kind:'backup',waiting:true,label:'USB 已断开，等待原手机重新连接',
        retries:1,waitSeconds:90,elapsed:180,index:1,count:3,saved:360000000}
      paint()
    })
    await page.locator('#activity [data-act=stop]').waitFor()
    await layout('reconnect')
    await shot('reconnect')
    await page.evaluate(()=>{
      state.busy=false
      state.job=null
      album={id:'empty',items:[]}
      state.album=album.id
      go('gallery')
    })
    await page.locator('#page .empty').waitFor()
    await layout('empty gallery')
    assert.deepEqual(errors,[])
    console.log('Edge UI passed: 8 views, 6 widths, dialogs and simulated backup.')
  } finally {
    await browser.close()
  }
}
check().catch(e=>{console.error(e);process.exitCode=1})
