// Offline measurement of the final HTML. Only open local, trusted books.
const fs=require('node:fs'),path=require('node:path'),os=require('node:os')
const {pathToFileURL}=require('node:url')
function engine(){
 const bundled=path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')
 for(const name of ['playwright',bundled]){
  try{return require(name).chromium}catch{}
 }
 throw Error('缺少 Node.js 的 playwright，无法测量实际网页尺寸')
}
function measure(){
 const rows=[],errors=[],get=id=>document.getElementById(id)
 const rect=node=>node.getBoundingClientRect()
 const width=innerWidth,height=innerHeight
 const outside=(r,b)=>r.left<b.left-1||r.top<b.top-1||r.right>b.right+1||r.bottom>b.bottom+1
 const screen={left:0,top:0,right:width,bottom:height}
 const px=r=>[r.width,r.height].map(v=>Math.round(v*10)/10)
 let reference
 function inspect(name,cover=false){
  const frame=get(cover?'front':'scene'),panel=rect(frame)
  const art=cover?rect(get('sky')):panel
  const board=frame.classList.contains('sorting')
  const page=rect(document.querySelector('main.book'))
  const scroll=[document.documentElement.scrollWidth,document.documentElement.scrollHeight]
  rows.push({name,art:px(art),panel:px(page),scroll})
  const fail=msg=>errors.push(name+' '+msg)
  // 每个分镜都检查控件的真实位置、边界和点击命中，包含整诗、背诗与讲解。
  function control(id,expected,label){
   const node=get(id),r=node&&rect(node)
   const visible=!!(r?.width&&r.height&&getComputedStyle(node).visibility==='visible'&&+getComputedStyle(node).opacity>0)
   if(visible!==expected)fail(label+(expected?'未显示':'应隐藏'))
   if(visible&&expected){
    const x=r.left+r.width/2,y=r.top+r.height/2
    if(node.disabled||!node.contains(document.elementFromPoint(x,y)))fail(label+'无法点击')
    if(id==='voice'){
     if(!node.closest('header nav')||r.bottom>page.top+1||!node.querySelector('svg use'))fail('播放／暂停须为顶部图标')
    }else if(id==='turnLeft'?x>panel.left+panel.width/2:x<panel.left+panel.width/2)fail(label+'位置颠倒')
   }
   return visible
  }
  rows.at(-1).controls={
   left:control('turnLeft',!cover&&at>0,'左翻页箭头'),
   right:control('turnRight',!cover&&at<last&&!pages[at].order,'右翻页箭头'),
   topPlayback:!cover&&control('voice',mode!=='end','顶部播放／暂停')
  }
  if(!cover&&get('bar').querySelector('#voice,#prev,button[aria-label="暂停"],button[aria-label="继续"]'))fail('底部重复放置播放或翻页按钮')
  if(!cover&&poetry&&[...get('bar').querySelectorAll('button')].some(btn=>/^(播放|暂停|继续|上一句|下一句|上一页|下一页)$/.test(btn.textContent.trim())||btn.querySelector('use[href="#pause"],use[href="#play"]')))fail('底部重复放置播放或翻页按钮')
  if(!cover&&poetry&&mode==='play'){
   const verse=get('poem')
   if(!verse.children[at]?.classList.contains('now')||verse.querySelectorAll('.now').length!==1)fail('当前诗句未同步高亮')
   if(verse.scrollWidth>verse.clientWidth+1)fail('诗句横向裁切')
  }
  const progress=get('readingProgress')
  if(!progress)fail('缺少阅读进度')
  else if(cover){
   if(rect(progress).height)fail('封面不应显示阅读进度')
  }else{
   const dots=[...progress.querySelectorAll('.pageDot')],label=get('pageCount'),r=rect(progress)
   const current=dots.findIndex(d=>d.getAttribute('aria-current')==='page')
   rows.at(-1).progress={current:current+1,total:dots.length,label:label?.textContent,size:px(r)}
   if(dots.length!==pages.length||current!==at||dots.filter(d=>d.hasAttribute('aria-current')).length!==1||label?.textContent!==(at+1)+' / '+pages.length)fail('进度与实际分镜不同步')
   if(!r.height||outside(r,page)||outside(r,screen)||getComputedStyle(progress).visibility==='hidden'||progress.scrollWidth>progress.clientWidth+1)fail('进度不可见或溢出')
   if([...dots,label].some(d=>!d||!rect(d).width||outside(rect(d),r)))fail('进度点或页数被裁切')
   for(const node of [get('study'),get('poem'),get('bar')]){
    if(rect(node).height&&rect(node).bottom>r.top+1)fail('进度与正文或控件重叠')
   }
   dots.forEach((d,i)=>{
    const style=getComputedStyle(d,'::before')
    if(!parseFloat(style.height)||!parseFloat(style.width)||(i===at)!==(parseFloat(style.width)>parseFloat(style.height)))fail('当前页标记形状异常')
   })
  }

  if(!art.width||!art.height)fail('图框为空')
  if(!board&&Math.abs(art.width*9/16-art.height)>1)fail('插画显示比例偏离 16:9 '+px(art).join('×'))
  if(!cover&&!board){
   if(reference&&Math.abs(reference-art.width)>1)fail('翻页后图框宽度改变')
   if(!poetry&&width>900&&height>650&&width/height>.8&&Math.abs(rows[0].art[0]-art.width)>1)fail('桌面封面与正文图框宽度不同')
   reference=art.width
   const img=frame.querySelector('img.art.active')
   if(!img||!img.naturalWidth)fail('插画未加载')
   else {
    const drawn=rect(img), magnification=drawn.width/panel.width
    if(outside(panel,drawn))fail('图片没有铺满图框')
    const factor=pages[at].art[1]?2.01:1
    if(!pages[at].stages&&(Math.abs(magnification-factor)>.02||Math.abs(drawn.height/panel.height-factor)>.02))fail('图片有额外缩放或裁切')
   }
  }
  if(cover&&outside(art,panel))fail('封面图被裁切')
  if(outside(page,screen)||scroll[0]>width+1||scroll[1]>height+1)fail('超出视口 '+scroll.join('×'))
  for(const node of document.querySelectorAll('header button,.turn,.copy h1,#start,#shelfResume,#paper,#study,#feedback,#bar,#timeline,#scene .spot,#scene .sortCard,#marks button')){
   const r=rect(node)
   if(!r.width||!r.height)continue
   const bound=node.closest('#front')?panel:node.closest('#scene')?panel:node.closest('#reader')?page:screen
   if(outside(r,bound))fail((node.id||node.className||node.tagName)+' 超出可见区域')
  }
 }
 voice=false
 goHome()
 inspect('封面',true)
 const read=(i)=>{
  if(poetry){mode='play';at=i;render()}
  else {mode='story';at=i;render()}
 }
 for(const usePy of book.pinyin?[false,true]:[false]){
  py=usePy
  for(let i=0;i<pages.length;i++){
   read(i)
   const p=pages[i], name='第'+(i+1)+'页'+(usePy?'拼音':'')
   inspect(name)
   for(let j=0;j<(p.choices||[]).length;j++){
    get('choices').children[j].click()
    inspect(name+'回应'+(j+1));cancel()
   }
   if(p.stages){
    const range=get('timeline')
    for(let j=0;j<p.stages.length;j++){
     const mark=get('marks')?.children[j]
     if(mark)mark.click()
     else{
      range.value=String(j)
      range.dispatchEvent(new Event('input'))
      range.dispatchEvent(new Event('change'))
     }
     inspect(name+'阶段'+(j+1));cancel()
    }
   }
   if(poetry&&!book.readingOnly&&book.kind!=='classical'){mode='quiz';at=i;render();inspect(name+'背诗')}
   if(poetry&&p.note){mode='explain';at=i;render();inspect(name+'讲解')}
  }
 }
 if(poetry){mode='end';at=last;render();inspect('结束页')}
 return {width,height,rows,errors:[...new Set(errors)]}
}
// 直接操作成品。measure() 已在隔离页面中关闭声音并逐页测量，先恢复封面。
async function exerciseReader(page,touch,log){
 page.setDefaultTimeout(3500)
 const info=await page.evaluate(()=>{
  cancel();voice=!!book.audioTracks;py=!!book.pinyinDefault;goHome()
  return {poetry,last,recorded:voice,notes:hasNotes&&!book.readingOnly,quiz:poetry&&!classic&&!book.readingOnly,
          order:!!pages[0].order,nextOrder:!!pages[1]?.order}
 })
 const click=selector=>touch?page.tap(selector):page.click(selector)
 const verify=async(index,mode,held=false)=>{
  const error=await page.evaluate(({index,expected,held})=>{
   if(mode!==expected||at!==index)return '应到 '+expected+' 第'+(index+1)+'页，实际 '+mode+' 第'+(at+1)+'页'
   if(el('pageCount').textContent!==(index+1)+' / '+pages.length||
      !el('pageTrack').children[index]?.hasAttribute('aria-current'))return '进度没有跟随翻页'
   if(mode==='play'&&!el('poem').children[index]?.classList.contains('now'))return '诗句高亮未跟随翻页'
   if(poetry&&scene.querySelector('.art.active')!==arts.get(pages[index].art.join(':')))return '插画未跟随翻页'
   if(held&&(!paused||(embedded&&!embedded.paused)))return '暂停后翻页发生了播放'
   if(mode==='quiz'&&(!shown&&playing))return '背诗提前朗读答案'
   if(mode!=='end'&&(!el('voice').closest('header nav')||el('voice').hidden))return '播放按钮不在顶部'
  },{index,expected:mode,held})
  if(error)throw Error(error)
 }
 const toggle=async hold=>{
  await click('header nav #voice')
  const ok=await page.evaluate(hold=>{
   const button=el('voice'),href=button.querySelector('use')?.getAttribute('href')
   return paused===hold&&href===(hold?'#play':'#pause')&&
    button.getAttribute('aria-label')===(hold?'继续':'暂停')&&(!embedded||embedded.paused===hold)
  },hold)
  if(!ok)throw Error(hold?'顶部暂停无效或图标不正确':'顶部继续无效或图标不正确')
 }
 async function checkPlayback(index){
  if(!info.recorded)return
  try{
   await page.waitForFunction(i=>{
    if(!embedded||embedded.paused||embedded.seeking||!Number.isFinite(embedded.duration)||at!==i)return false
    const start=mode==='play'?(book.audioCues?.[i]??embedded.duration*offsets[i]/verseText.length):0
    return embedded.currentTime>start+.015&&embedded.currentTime<start+1.2
   },index)
  }catch{throw Error('内嵌录音未从第'+(index+1)+'页正确播放')}
 }
 async function swipe(dir){
  const box=await page.locator('#scene').boundingBox()
  const cdp=await page.context().newCDPSession(page)
  try{
   for(const f of [.72,.62,.46,.28]){
    const x=box.x+box.width*(dir>0?f:1-f),y=box.y+box.height*.5
    await cdp.send('Input.dispatchTouchEvent',{type:f===.72?'touchStart':'touchMove',touchPoints:[{x,y}]})
   }
   await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]})
   await page.waitForTimeout(80)
  }finally{await cdp.detach()}
 }
 const mode=info.poetry?'play':'story'
 const active=info.poetry||info.recorded
 await click('#start')
 if(!info.poetry&&info.order){log.push('排序起始页，按排序流程另测');return}
 await verify(0,mode)
 if(active){
  await checkPlayback(0)
  await toggle(true)
  const t=await page.evaluate(()=>embedded?.currentTime)
  await page.waitForTimeout(120)
  if(!await page.evaluate(t=>paused&&(!embedded||Math.abs(embedded.currentTime-t)<.025),t))throw Error('暂停后朗读仍在前进')
  await toggle(false);await checkPlayback(0);await toggle(true)
  log.push(info.recorded?'内嵌录音暂停、继续':'静音计时暂停、继续')
 }
 if(info.last&&(info.poetry||!info.nextOrder)){
  await click('#turnRight');await verify(1,mode,active)
  await click('#turnLeft');await verify(0,mode,active)
  log.push('双向箭头')
  await page.keyboard.press('ArrowRight');await verify(1,mode,active)
  await page.keyboard.press('ArrowLeft');await verify(0,mode,active)
  log.push('键盘左右键')
  if(touch){
   await swipe(1);await verify(1,mode,active)
   await swipe(-1);await verify(0,mode,active)
   log.push('双向触屏滑动')
  }
  await click('#pageTrack button:nth-child(2)');await verify(1,mode,active)
  log.push('进度点跳页')
  if(active){
   await toggle(false);await checkPlayback(1);await verify(1,mode)
   log.push('翻页后从选中页继续')
  }
  if(info.poetry){
   await click('#turnLeft');await verify(0,mode);await checkPlayback(0)
   await click('#turnRight');await verify(1,mode);await checkPlayback(1)
   if(!await page.evaluate(()=>!paused&&!!playing))throw Error('连读中手动翻页后没有继续')
   log.push('播放中双向翻页')
  }
 }
 if(!info.poetry)return
 if(!info.last)await toggle(false)
 if(info.recorded){
  // 跳到末段加速验证自然结束事件。整首不跳转的连读另行核听。
  await page.evaluate(()=>{embedded.currentTime=Math.max(0,embedded.duration-.18)})
  await page.waitForSelector('#repeat')
 }else await page.evaluate(()=>end())
 await verify(info.last,'end')
 if(info.quiz){
  await click('#quiz');await verify(0,'quiz')
  if(info.last){await click('#turnRight');await verify(1,'quiz');await click('#turnLeft');await verify(0,'quiz')}
  if(!await page.isVisible('#show'))throw Error('背诗未隐藏答案')
  await click('#show')
  if(info.recorded){await click('header nav #voice');await checkPlayback(0);await toggle(true);await toggle(false)}
  await click('#back');log.push('看图背诗')
 }
 if(info.notes){
  await click('#explain');await verify(0,'explain')
  if(info.recorded){await checkPlayback(0);await toggle(true)}
  if(info.last){
   await click('#turnRight');await verify(1,'explain',info.recorded)
   await click('#turnLeft');await verify(0,'explain',info.recorded)
  }
  if(info.recorded){await toggle(false);await checkPlayback(0)}
  await click('#back');log.push('讲解')
 }
 await click('#repeat');await verify(0,'play');await checkPlayback(0)
 log.push('末页重播')
}
async function check(file){
 const chromium=engine()
 const executablePath=[process.env.AQING_CHROME,chromium.executablePath(),
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe','/usr/bin/chromium',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'].find(p=>p&&fs.existsSync(p))
 const browser=await chromium.launch({executablePath,headless:true})
 try{
  const results=[]
  for(const [width,height] of [[1440,900],[1280,800],[1033,697],[768,1024],[375,812],[844,390]]){
   const page=await browser.newPage({viewport:{width,height},offline:true,hasTouch:width<1000,reducedMotion:'reduce'})
   const errors=[]
   page.on('pageerror',e=>errors.push(e.message))
   await page.goto(pathToFileURL(path.resolve(file)).href,{timeout:15000})
   await page.evaluate(async()=>{
    await document.fonts.ready
    await Promise.all([...document.querySelectorAll('#sky,img.art')].map(img=>img.decode()))
   })
   const result=await page.evaluate(measure)
   if([1280,375,844].includes(width)){
    result.operations=[]
    try{
     await exerciseReader(page,width<1000,result.operations)
    }catch(e){result.errors.unshift('翻页与播放验收失败（已完成 '+(result.operations.join('、')||'无')+'）'+e.message.slice(0,240))}
   }
   result.errors.push(...errors)
   results.push(result)
   await page.close()
  }
  return results
 }finally{await browser.close()}
}
check(process.argv[2]).then(viewports=>{
 console.log(JSON.stringify(viewports))
 if(viewports.some(v=>v.errors.length))process.exitCode=1
}).catch(e=>{console.error(e);process.exitCode=2})
