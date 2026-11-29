"""Browser smoke test with a simulated Supabase server; never touches production."""
import json, os, re
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
# Inline the actual sources: this works even in restricted CI where navigation
# to localhost and third-party CDNs is blocked. No production requests are sent.
mock="""(function(){const store=new Map();for(const k of ['localStorage','sessionStorage']){const m=new Map();Object.defineProperty(window,k,{configurable:true,value:{getItem:k=>m.has(k)?m.get(k):null,setItem:(k,v)=>m.set(k,String(v)),removeItem:k=>m.delete(k),clear:()=>m.clear()}})}})();window.SITEWARRIOR_CONFIG={supabaseUrl:'https://test.invalid',supabasePublishableKey:'mock'};window.supabase={createClient(){let current=JSON.parse(sessionStorage.getItem('mockuser')||'null'),listeners=[];return {auth:{getSession:async()=>({data:{session:current?{user:current}:null}}),getUser:async()=>({data:{user:current}}),signInWithPassword:async({email})=>{let n=email.split('@')[0];current={id:n,email};sessionStorage.setItem('mockuser',JSON.stringify(current));return {data:{user:current},error:null}},signOut:async()=>{current=null;sessionStorage.removeItem('mockuser');listeners.forEach(f=>f('SIGNED_OUT'));return {error:null}},onAuthStateChange(f){listeners.push(f)}},from(table){let query={select(){return query},eq(){return query},single:async()=>({data:{display_name:current.id},error:null}),maybeSingle:async()=>await window.mockRead()};return query},rpc:async(name,p)=>await window.mockSave(p)}}};"""
html=(ROOT/'v27/index.html').read_text()
html=re.sub(r'<script src="[^"]+"[^>]*></script>',lambda m: '<script>'+((ROOT/'v27/merge.js').read_text() if 'merge.js' in m[0] else (ROOT/'v27/cloud-v27.js').read_text() if 'cloud-v27.js' in m[0] else (ROOT/'v27/task-parser.js').read_text() if 'task-parser.js' in m[0] else mock if 'config.js' in m[0] else 'window.tailwind={}' if 'tailwindcss.com' in m[0] else 'window.lucide={createIcons(){}}' if 'lucide' in m[0] else '')+'</script>',html)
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
    kari.evaluate("openScope28('marketing')")
    def submit(txt):
        kari.locator('#aiCommand').fill(txt)
        kari.locator('.ai-bar button[type=submit]').click()
        kari.get_by_role('button',name=re.compile('Create valid records')).click()
        saved()
    submit('Add task [Create two prototypes for Curtis], category: Marketing, priority, assignee: Adi')
    t=state['row']['payload']['tasks'][-1];assert (t['title'],t['category'],t['priority'],t['owner'])==('Create two prototypes for Curtis','marketing','High','Adi'),t
    submit('Add task [Update leads, and CRM], category: SALES, priority: P2, deadline: tomorrow, description: "Update English, Polish", comment: "Hello, Adi"\nAdd task [Prepare Joshua contract], category: Admin, assignee: Kari, estimate: 30min, client: Joshua')
    ts=state['row']['payload']['tasks'];assert len(ts)==3;assert ts[1]['title']=='Update leads, and CRM' and ts[1]['description']=='Update English, Polish' and ts[1]['activity'][-1]['text']=='Hello, Adi';assert ts[2]['timeEstimate']=='30m'
    submit(json.dumps([{'action':'add_task','title':'JSON task','category':['Design','Marketing'],'status':'In progress','priority':'P3','assignee':'Martyna','time_estimate':120,'start_date':'today','deadline':'in 3 days','next_step':'Test','completed':False},{'action':'add_task','title':'Invalid','category':'Does not exist'}]))
    ts=state['row']['payload']['tasks'];assert len(ts)==4;assert ts[-1]['workflow']=='progress' and ts[-1]['categories']==['design','marketing'] and ts[-1]['owner']=='Martyna' and ts[-1]['timeEstimate']=='120m'
    # Deterministic dates, estimates, linked IDs, aliases and validation.
    assert kari.evaluate("TaskParser298.parseDate('in 3 days',new Date(2026,10,28,12))")=='2026-12-01'
    assert kari.evaluate("TaskParser298.parseDate('Friday',new Date(2026,10,28,12))")=='2026-12-04'
    assert kari.evaluate("TaskParser298.parseDate('29.11.2026')")=='2026-11-29'
    for text,minutes in [('30min',30),('30 minutes',30),('30m',30),('1h',60),('1 hour',60),('1.5h',90),('2h 30min',150),('90 minutes',90)]:
        assert kari.evaluate('(v)=>TaskParser298.estimate(v)',text)==minutes
    assert kari.evaluate("TaskParser298.normalize(TaskParser298.textTask('Dodaj zadanie [Test], kategoria: projektowanie, priorytet: P1, przypisane do: martyna, termin: jutro, opis: Test')).owner")=='Martyna'
    assert kari.evaluate("TaskParser298.normalize(TaskParser298.textTask('Add task [Test], category: Design, deadline: tomorrow')).priority") == ''
    for obj in [{'title':'Bad','assignee':'Unknown'},{'title':'Bad','start_date':'tomorrow','deadline':'yesterday'},{'title':'Bad','deadline':'31/02/2026'},{'title':'Bad','category':'Missing'}]:
        assert kari.evaluate('(o)=>{try{TaskParser298.normalize(o);return false}catch{return true}}',obj)
    assert kari.evaluate("TaskParser298.normalize({title:'Dependency check',blocked_by:'Prepare Joshua contract'}).blockedBy") == ts[2]['id']
    # Cancel and duplicate confirmation must not create additional records.
    kari.locator('#aiCommand').fill('Add task Cancel me');kari.locator('.ai-bar button[type=submit]').click();kari.get_by_role('button',name='Cancel',exact=True).click();assert kari.evaluate('s.tasks.length')==4
    # Existing non-task actions continue through the old creation service.
    kari.evaluate("applyPayload([{action:'add_lead',company:'Test lead',deadline:date()},{action:'add_deal',company:'Test deal',deadline:date()},{action:'add_event',title:'Test event',date:date()},{action:'add_invoice',company:'Test invoice',value:500,status:'Paid'}])");saved()
    assert len(state['row']['payload']['leads'])==1 and len(state['row']['payload']['deals'])==1 and len(state['row']['payload']['invoices'])==1
    assert any(x['title']=='Test event' for x in state['row']['payload']['events'])
    assert kari.evaluate("TaskParser298.normalize({title:'Linked task',linked_record:'Test deal'}).parentKind")=='deals'
    martyna=page('Martyna');assert martyna.evaluate('s.tasks.length')==6
    assert not errors,errors
    print('PASS: preview, bulk, JSON, validation, date/time aliases, links, cancellation, non-task actions, cloud save, second account');browser.close()
