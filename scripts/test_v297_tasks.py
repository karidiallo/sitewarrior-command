"""Browser smoke test with a simulated Supabase server; never touches production."""
import json, os, re
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
# Inline the actual sources: this works even in restricted CI where navigation
# to localhost and third-party CDNs is blocked. No production requests are sent.
mock="""(function(){const store=new Map();for(const k of ['localStorage','sessionStorage']){const m=new Map();Object.defineProperty(window,k,{configurable:true,value:{getItem:k=>m.has(k)?m.get(k):null,setItem:(k,v)=>m.set(k,String(v)),removeItem:k=>m.delete(k),clear:()=>m.clear()}})}})();window.SITEWARRIOR_CONFIG={supabaseUrl:'https://test.invalid',supabasePublishableKey:'mock'};window.supabase={createClient(){let current=JSON.parse(sessionStorage.getItem('mockuser')||'null'),listeners=[];return {auth:{getSession:async()=>({data:{session:current?{user:current}:null}}),getUser:async()=>({data:{user:current}}),signInWithPassword:async({email})=>{let n=email.split('@')[0];current={id:n,email};sessionStorage.setItem('mockuser',JSON.stringify(current));return {data:{user:current},error:null}},signOut:async()=>{current=null;sessionStorage.removeItem('mockuser');listeners.forEach(f=>f('SIGNED_OUT'));return {error:null}},onAuthStateChange(f){listeners.push(f)}},from(table){let query={select(){return query},eq(){return query},single:async()=>({data:{display_name:current.id},error:null}),maybeSingle:async()=>await window.mockRead()};return query},rpc:async(name,p)=>await window.mockSave(p)}}};"""
html=(ROOT/'v27/index.html').read_text()
html=re.sub(r'<script src="[^"]+"[^>]*></script>',lambda m: '<script>'+((ROOT/'v27/merge.js').read_text() if 'merge.js' in m[0] else (ROOT/'v27/cloud-v27.js').read_text() if 'cloud-v27.js' in m[0] else mock if 'config.js' in m[0] else 'window.tailwind={}' if 'tailwindcss.com' in m[0] else 'window.lucide={createIcons(){}}' if 'lucide' in m[0] else '')+'</script>',html)
state={'row':None,'fail':False};errors=[]
def read():return {'data':state['row'],'error':None}
def save(p):
    current=(state['row'] or {}).get('revision',0)
    if state['fail']:return {'data':None,'error':{'code':'OFFLINE','message':'Test write failed'}}
    if p['p_expected_revision']!=current:return {'data':None,'error':{'code':'40001','message':'Revision conflict'}}
    state['row']={'revision':current+1,'payload':p['p_payload']};return {'data':current+1,'error':None}
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox','--disable-dev-shm-usage'],headless=True)
    def page(name):
        c=browser.new_context();pg=c.new_page();pg.set_default_timeout(5000);pg.on('pageerror',lambda e: errors.append(str(e)));pg.expose_function('mockRead',read);pg.expose_function('mockSave',save);pg.set_content(html,wait_until='domcontentloaded');pg.locator('#loginScreen input[name=email]').fill(name+'@test.invalid');pg.locator('#loginScreen input[name=password]').fill('fake');pg.locator('#loginScreen button[type=submit]').click();pg.wait_for_function('ready27===true',timeout=8000);return pg
    kari=page('Kari'); assert kari.evaluate('s.tasks.length')==0; assert kari.evaluate('activeUser()')=='Kari';
    def saved(pg=kari): pg.wait_for_function('!dirty27()&&!busy27&&!blocked27',timeout=8000)
    assert kari.evaluate("page==='tasks'&&taskScope28==='all'")
    for cat in ['design','marketing','admin']:
        kari.evaluate(f"openScope28('{cat}');newScoped28('{cat}')")
        f=kari.locator('#detailform29');f.locator('[name=title]').fill('Task '+cat);f.locator('[name=priority]').select_option('P2');f.get_by_role('button',name='Save changes').click();saved()
    assert len(state['row']['payload']['tasks'])==3
    assert all(t['priority']=='P2' for t in state['row']['payload']['tasks'])
    kari.evaluate("openScope28('all')");assert kari.locator('.task-card').count()==3
    kari.locator('#aiCommand').fill('Dodaj zadanie Przygotuj ofertę,  SPRZEDAŻ , P1');kari.locator('#aiCommand').press('Enter');saved()
    t=state['row']['payload']['tasks'][-1];assert (t['category'],t['priority'])==('sales','P1'),t
    kari.evaluate("applyPayload([{action:'add_task',title:'AI one',categories:[' DESIGN ',' Finance '],priority:'P3'},{action:'add_task',title:'AI two',category:'New category',priority:'P4',owner:'Martyna'}])");saved()
    ts=state['row']['payload']['tasks'];assert len(ts)==6;assert ts[-2]['categories']==['design','finance'];assert ts[-1]['category'].startswith('custom-');assert ts[-1]['owner']=='Martyna'
    kari.evaluate("openScope28('design')");assert kari.locator('.task-card').count()==2
    kari.evaluate("openScope28('finance')");assert kari.locator('.task-card').count()==1
    kari.evaluate("openScope28('all');setFilter('owner','Martyna')");assert kari.locator('.task-card').count()==1
    kari.get_by_role('button',name='Clear filters').click();assert kari.locator('.task-card').count()==6
    assert '6 tasks' in kari.locator('#cloudcounts297').inner_text()
    martyna=page('Martyna');assert martyna.evaluate('s.tasks.length')==6;assert martyna.evaluate('assigned().length')==1
    kari.evaluate("openScope28('design');newScoped28('design')");f=kari.locator('#detailform29');f.locator('[name=title]').fill('Two categories');f.locator('details').filter(has_text='Additional categories').evaluate('(e)=>e.open=true');f.locator('[name=extraCategories][value=marketing]').check();f.locator('[name=priority]').select_option('P4');f.get_by_role('button',name='Save changes').click();saved();assert state['row']['payload']['tasks'][-1]['categories']==['design','marketing']
    martyna.evaluate('refresh27()');martyna.wait_for_function('s.tasks.length===7');assert martyna.locator('.task-card').count()==7
    # Simulate a failed save: preserve local data and retry, not destructive reset.
    state['fail']=True;kari.evaluate("applyPayload({action:'add_task',title:'Recovery test',category:'Admin'})");kari.wait_for_function('blocked27===true');assert len(state['row']['payload']['tasks'])==7;assert kari.evaluate('s.tasks.length')==8;assert kari.locator('#sw-cloud-recovery').is_visible()
    state['fail']=False;kari.evaluate('retry27()');saved();assert len(state['row']['payload']['tasks'])==8
    kari2=page('Kari');assert kari2.evaluate('s.tasks.length')==8;assert kari2.locator('.task-card').count()==8
    assert not errors,errors
    print('PASS: 8 tasks, categories, P1-P4, AI, filters, multi-category manual/AI, second account, failed-save recovery, reload');browser.close()
