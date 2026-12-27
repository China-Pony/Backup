const assert=require('node:assert/strict')
const {chromium}=require('playwright-core')

async function check(){
  const browser=await chromium.launch({channel:'msedge',headless:true})
  try{
    const page=await browser.newPage()
    const cdp=await page.context().newCDPSession(page)
    const errors=[]
    page.on('pageerror',e=>{console.error(e.stack);errors.push(e.message)})
    page.setDefaultTimeout(12000)
    await page.goto(process.env.TEST_URL)
    await page.waitForFunction(()=>state?.windowMode==='browser')
    await page.locator('[data-nav=gallery]').click()
    await page.waitForSelector('.photo-box')
    await page.locator('[data-act=virtualMode]').click()
    await page.fill('#photoQ','Camera')
    await page.selectOption('#photoOrder','old')
    await page.locator('[data-act=photoNext]').click()
    await page.locator('[data-pick]').first().check()
    await page.waitForFunction(()=>album.studio.draft.length===1)
    await page.waitForTimeout(850)
    await page.evaluate(()=>location.hash='page')
    await page.reload()
    await page.waitForFunction(()=>view==='gallery'&&album?.studio?.draft.length===1&&photoStart===30)
    assert.equal(await page.inputValue('#photoQ'),'Camera')
    assert.equal(await page.inputValue('#photoOrder'),'old')
    await page.locator('[data-act=draftLoad]').click()
    assert.equal(await page.locator('[data-pick]:checked').count(),1)
    await page.waitForTimeout(750)
    // Headless Edge can keep a visible page active despite Page.setWebLifecycleState.
    await cdp.send('Debugger.enable')
    const paused=new Promise(resolve=>cdp.once('Debugger.paused',resolve))
    const blocked=cdp.send('Runtime.evaluate',{expression:'debugger;'})
    await paused
    console.log('Frozen after page, filters and selection restore',new Date().toISOString())
    await new Promise(r=>setTimeout(r,Number(process.env.FREEZE_SECONDS)*1000))
    const refreshed=page.waitForResponse(r=>r.url().endsWith('/api')&&['ping','state'].includes(r.request().postDataJSON()?.op)&&r.ok())
    await cdp.send('Debugger.resume')
    await blocked
    await refreshed
    const woke=page.waitForResponse(r=>r.url().endsWith('/api')&&r.request().postDataJSON()?.op==='state'&&r.ok())
    await page.evaluate(()=>document.dispatchEvent(new Event('resume')))
    await woke
    await page.waitForFunction(()=>!polling&&!wakeSoon)
    assert.equal(await page.locator('#linkStatus').isVisible(),false)
    assert.equal(await page.locator('[data-pick]:checked').count(),1)
    let fault='http'
    await page.route('**/api',route=>{
      const op=route.request().postDataJSON()?.op
      if(fault&&['state','ping'].includes(op)){
        if(fault==='network')return route.abort()
        return route.fulfill({status:fault==='http'?400:403,json:{error:'模拟业务错误'}})
      }
      return route.continue()
    })
    for(const [mode,kind] of [['http','http'],['session','session'],['network','timeout']]){
      fault=mode
      await page.evaluate(()=>wakePage())
      await page.waitForFunction(k=>document.querySelector('#linkStatus').dataset.kind===k,kind)
    }
    fault=''
    await page.evaluate(()=>wakePage())
    await page.waitForSelector('#linkStatus',{state:'hidden'})
    let submitted=0
    await page.route('**/api',route=>{
      if(route.request().postDataJSON()?.op==='start'){submitted++;return route.abort()}
      return route.fallback()
    })
    await page.evaluate(()=>start('scan').catch(()=>{}))
    await page.evaluate(()=>document.dispatchEvent(new Event('resume')))
    await page.waitForTimeout(1200)
    assert.equal(submitted,1)
    assert.deepEqual(errors,[])
    console.log('Edge recovered after freeze, HTTP, session and network errors')
  }finally{await browser.close()}
}
check().catch(err=>{console.error(err);process.exitCode=1})
