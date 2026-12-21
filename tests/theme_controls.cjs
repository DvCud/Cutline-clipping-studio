const assert = require('node:assert/strict')
const vm = require('node:vm')
const html = require('node:fs').readFileSync('index.html','utf8')
const init = html.split('<script id="themeInit">')[1].split('</script>')[0]
let saved
function openStudio(dark,blocked=false){
 const storage = {
  getItem(){if(blocked)throw Error();return saved},
  setItem(key,value){if(blocked)throw Error();assert.equal(key,'cutline.theme');saved=value}
 }
 const root={dataset:{}},button={setAttribute(k,v){this[k]=v}}
 const system={matches:dark,addEventListener(k,cb){this.onchange=cb}}
 const document={documentElement:root,getElementById:()=>button,addEventListener(k,cb){this.ready=cb}}
 vm.runInNewContext(init,{document,localStorage:storage,window:{matchMedia:()=>system}})
 document.ready()
 return {button,root,system}
}
const first=openStudio(false)
assert.equal(first.root.dataset.theme,'light')
first.system.matches=true
first.system.onchange()
assert.equal(first.button['aria-pressed'],'true')
first.button.onclick()
assert.equal(saved,'light')
const next=openStudio(true)
assert.equal(next.root.dataset.theme,'light')
next.button.onclick()
assert.equal(openStudio(false).root.dataset.theme,'dark')
const restricted=openStudio(false,true)
restricted.button.onclick()
assert.equal(restricted.root.dataset.theme,'dark')
console.log('Theme controls passed')
