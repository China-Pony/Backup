// Run only when web/logo.svg changes. Normal releases use the checked-in .ico.
const {chromium}=require('playwright-core')
const fs=require('node:fs')
const path=require('node:path')
const web=path.join(__dirname,'web')

// Windows PowerShell uses .NET Framework. Its Icon.ToBitmap misreads PNG
// frames at small sizes, so store them as bottom-up 32-bit Windows bitmaps.
function bitmap(n,rgba){
  const stride=4*Math.ceil(n/32)
  const pixels=n*n*4
  const dib=Buffer.alloc(40+pixels+n*stride)
  dib.writeUInt32LE(40,0)
  dib.writeUInt32LE(n,4)
  dib.writeUInt32LE(n*2,8)
  dib.writeUInt16LE(1,12)
  dib.writeUInt16LE(32,14)
  dib.writeUInt32LE(pixels,20)
  for(let y=0;y<n;y++) for(let x=0;x<n;x++){
    const src=((n-y-1)*n+x)*4, dest=40+(y*n+x)*4
    dib[dest]=rgba[src+2]
    dib[dest+1]=rgba[src+1]
    dib[dest+2]=rgba[src]
    dib[dest+3]=rgba[src+3]
    if(!rgba[src+3])dib[40+pixels+y*stride+(x>>3)]|=128>>(x%8)
  }
  return dib
}

async function compileIcon() {
  const sizes=[16,20,24,32,40,48,64,128,256]
  const svg=fs.readFileSync(path.join(web,'logo.svg'),'utf8')
  const browser=await chromium.launch({channel:'msedge',headless:true})
  try {
    const page=await browser.newPage()
    const directory=Buffer.alloc(6+16*sizes.length)
    directory.writeUInt16LE(1,2)
    directory.writeUInt16LE(sizes.length,4)
    const files=[directory]
    let offset=directory.length
    for(const [index,n] of sizes.entries()){
      const data=await page.evaluate(async({svg,n})=>{
        const image=new Image()
        image.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(
          svg.replace('<svg ', '<svg width="'+n+'" height="'+n+'" '))
        await image.decode()
        const canvas=document.createElement('canvas')
        canvas.width=canvas.height=n
        const ctx=canvas.getContext('2d')
        ctx.drawImage(image,0,0)
        if(n===256)return canvas.toDataURL('image/png').split(',')[1]
        return Array.from(ctx.getImageData(0,0,n,n).data)
      },{svg,n})
      const frame=n===256?Buffer.from(data,'base64'):bitmap(n,data)
      const row=6+16*index
      directory[row]=directory[row+1]=n%256
      directory.writeUInt16LE(1,row+4)
      directory.writeUInt16LE(32,row+6)
      directory.writeUInt32LE(frame.length,row+8)
      directory.writeUInt32LE(offset,row+12)
      files.push(frame)
      offset+=frame.length
    }
    fs.writeFileSync(path.join(web,'logo.ico'),Buffer.concat(files))
  } finally { await browser.close() }
}
compileIcon().catch(error=>{console.error(error);process.exitCode=1})
