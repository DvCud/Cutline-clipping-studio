const assert = require('node:assert/strict')
const vm = require('node:vm')
const script = require('node:fs').readFileSync('index.html','utf8').split('<script>')[1].split('</script>')[0]
new Function(script)
const nodes={}, $=id=>nodes[id]??={dataset:{}}
const form=$('#prefForm')
form.elements=Object.fromEntries(['language','focus','seconds','layout','learn'].map(k=>[k,{}]))
const requests=[]
let refreshes=0,visible=false
$('#preferences').showModal=()=>visible=true
$('#preferences').close=()=>visible=false
const env={
 $,last:'old',clipLimit:50,notice:msg=>{if(!msg.includes('saved'))throw Error(msg)},
 refresh:()=>refreshes++,
 FormData:class {constructor(f){return Object.entries(f.elements).map(([k,v])=>[k,String(v.value)])}},
 post:async(route,body)=>{
  requests.push([route,JSON.parse(body)])
  return {ok:true,json:async()=>({identity:'kick.com/demo',votes:{favorite:1},weights:{reaction:.6},
    language:'hi',focus:'reaction',seconds:24,layout:'bl',learn:true})}
 }
}
vm.runInNewContext(script.slice(script.indexOf('let favoritesOnly='),script.indexOf('const panel=')),env)
;(async()=>{
 const file='example.mp4'
 await env.openPreferences(file)
 assert(visible)
 assert.equal(form.elements.layout.value,'bl')
 form.elements.learn.checked=false
 await form.onsubmit({preventDefault(){}})
 assert(!visible)
 assert.deepEqual(requests[1],['profile',{file,settings:{language:'hi',focus:'reaction',seconds:24,layout:'bl',learn:false}}])
 const buttons=['skip','keep','favorite'].map(value=>({value,setAttribute(k,v){this[k]=v}}))
 const why={}
 const box={querySelectorAll:()=>buttons,querySelector:()=>why}
 await env.rate(file,'favorite',box)
 assert(buttons[2]['aria-pressed'])
 await env.rate(file,'',box)
 assert(buttons.every(b=>!b['aria-pressed']&&!b.disabled))
 await env.rate(file,'skip',box,'speaker')
 assert.deepEqual(requests.at(-1),['feedback',{file,vote:'skip',reason:'speaker'}])
 assert(!why.disabled)
 assert.equal(refreshes,3)
 console.log('Creator controls passed')
})().catch(e=>{console.error(e);process.exitCode=1})
