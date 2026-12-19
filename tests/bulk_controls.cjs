const assert=require('node:assert/strict')
const js=require('fs').readFileSync('index.html','utf8').split('<script>')[1].split('</script>')[0]
new Function(js)
const vm=require('node:vm')
const nodes={}, $=id=>nodes[id]??={}
const cards=['a','b','c'].map((id,i)=>{
 const box={checked:false,closest:()=>card}
 const card={id,dataset:{source:i===2?'two':'one'},querySelector:q=>q==='video'?{pause(){},load(){},removeAttribute(){}}:box,box}
 return card
})
$('#grid').children=cards
$('#folders').children=[]
const calls=[]
let undo,info,confirmed=false
const ctx=vm.createContext({$,document:{
 querySelectorAll:()=>cards.filter(c=>!c.hidden).map(c=>c.box),
 getElementById:id=>cards.find(c=>c.id===id)
},confirm:()=>confirmed,notice:(msg,items)=>{info=msg;undo=items},refresh(){},
 post:async(path,data)=>{
  assert.equal(path,'batch')
  const {files,restore}=JSON.parse(data)
  files.forEach(id=>calls.push([restore?'restore':'delete',id]))
  return {ok:true,json:async()=>({moved:files.filter(f=>f!=='b'),failed:files.includes('b')?{b:'scheduled'}:{}})}
 }})
vm.runInContext(js.slice(js.indexOf('function filter()'),js.indexOf('function showJob('))+
 js.slice(js.indexOf('async function transferClip'),js.indexOf('function showTrash')),ctx)
async function run(){
 $('#filter').value=''
 ctx.filter()
 ctx.selectVisible(true)
 assert.equal($('#bulkCount').textContent,'3 selected')
 $('#filter').value='one'
 ctx.filter()
 assert.equal(cards[2].box.checked,false)
 assert.equal($('#bulkCount').textContent,'2 selected')
 $('#bulkDelete').onclick()
 assert.equal(calls.length,0)
 confirmed=true
 $('#bulkDelete').onclick()
 await new Promise(resolve=>setImmediate(resolve))
 assert.deepEqual(calls,[['delete','a'],['delete','b']])
 assert.match(info,/1 failed/)
 assert.equal(cards[1].box.checked,true)
 assert.equal(cards[0].box.checked,false)
 assert.equal($('#pickAll').indeterminate,true)
 await ctx.moveBatch(undo,true)
 assert.deepEqual(calls.slice(2),[['restore','a']])
 $('#clearPicks').onclick()
 assert.equal($('#bulkDelete').disabled,true)
 console.log('Bulk controls passed')
}
run().catch(e=>{console.error(e);process.exitCode=1})
