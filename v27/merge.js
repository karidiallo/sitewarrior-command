/* Pure snapshot merge helpers. CommonJS export only for local tests. */
(function(root){
'use strict';
const MISSING=Symbol('missing');
const plain=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const canon=x=>Array.isArray(x)?x.map(canon):plain(x)?Object.fromEntries(Object.keys(x).sort().map(k=>[k,canon(x[k])])):x;
const equal=(a,b)=>a===MISSING||b===MISSING?a===b:JSON.stringify(canon(a))===JSON.stringify(canon(b));
const clone=x=>x===MISSING?x:structuredClone(x);
function identity(x){if(plain(x)&&typeof x.id==='string')return 'id:'+x.id;if(plain(x)&&typeof x.a==='string'&&typeof x.b==='string')return 'edge:'+JSON.stringify([x.a,x.b].sort());return null;}
const keyed=arr=>Array.isArray(arr)&&arr.every(x=>identity(x)!==null)&&new Set(arr.map(identity)).size===arr.length;
const strings=arr=>Array.isArray(arr)&&arr.every(x=>typeof x==='string');
function merge(base,local,remote){
 const conflicts=[];
 const own=(obj,k)=>Object.hasOwn(obj,k)?obj[k]:MISSING;
 function visit(b,l,r,path){
  if(equal(l,b))return clone(r);if(equal(r,b)||equal(l,r))return clone(l);
  if(plain(b)&&plain(l)&&plain(r)){
   const pairs=[];for(const k of new Set([...Object.keys(b),...Object.keys(l),...Object.keys(r)])){
    const value=visit(own(b,k),own(l,k),own(r,k),path+'.'+k);if(value!==MISSING)pairs.push([k,value]);
   }return Object.fromEntries(pairs);
  }
  if(keyed(b)&&keyed(l)&&keyed(r)){
   const maps=[b,l,r].map(a=>new Map(a.map(x=>[identity(x),x])));const ids=new Set([...r.map(identity),...l.map(identity),...b.map(identity)]),out=[];
   for(const id of ids){const vals=maps.map(m=>m.has(id)?m.get(id):MISSING);const v=visit(...vals,path+'['+id+']');if(v!==MISSING)out.push(v);}
   return out;
  }
  // Only these fields are append-only sets; don't silently union other arrays.
  if((path.startsWith('$.mentionRead.')||path==='$.importedLinks')&&[b,l,r].every(strings)&&b.every(x=>l.includes(x)&&r.includes(x)))return [...new Set([...r,...l])];
  conflicts.push(path);return clone(l);
 }
 const value=visit(base,local,remote,'$');return {value,conflicts};
}
const api={equal,merge};if(typeof module==='object'&&module.exports)module.exports=api;else root.SWV27Merge=api;
})(globalThis);
