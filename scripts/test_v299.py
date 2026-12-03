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
    kari.locator('#top .lang button').filter(has_text='PL').click();assert kari.evaluate("s.lang==='PL'")
    kari.locator('#top .lang button').filter(has_text='EN').click();assert kari.evaluate("s.lang==='EN'")
    kari.get_by_role('button',name='Add / manage categories').click()
    kari.locator('.manage299 input[name=name]').fill('Web');kari.locator('.manage299 button[type=submit]').click();saved()
    assert kari.evaluate("!!resolveCat297('web')")
    kari.evaluate("closeModal();manage299('status')");kari.locator('.manage299 input[name=name]').fill('Review');kari.locator('.manage299 button[type=submit]').click();saved()
    assert kari.evaluate("!!resolveStatus299('review')")
    kari.evaluate('closeModal()');kari.locator('#aiCommand').fill('Add task [Test review], category: Web, status: Review, assignee: Martyna, P2');kari.locator('.ai-bar button[type=submit]').click();kari.get_by_role('button',name=re.compile('Create valid records')).click();saved()
    task=state['row']['payload']['tasks'][0];assert task['owner']=='Martyna' and task['priority']=='P2' and task['workflow'].startswith('status-')
    kari.evaluate("openScope28('all');taskView28='list';renderContent()")
    row=kari.locator('#task-'+task['id']);row.locator('select[aria-label=Priority]').select_option('P1');saved();assert state['row']['payload']['tasks'][0]['priority']=='P1'
    row.locator('select[aria-label=Status]').select_option('progress');saved();assert state['row']['payload']['tasks'][0]['workflow']=='progress'
    kari.evaluate("openModal('tasks',s.tasks[0].id)");assert kari.locator('#detailform29 .catgroup299').count()==1
    kari.on('dialog',lambda d:d.accept());kari.get_by_role('button',name='Create project from task').click();saved()
    assert kari.evaluate("s.tasks[0].projectId===s.projects[0].id")
    kari.evaluate("openScope28('all')");kari.get_by_role('button',name='Add project board').click();assert kari.locator('#detailform29').count()==1;kari.evaluate('closeModal()')
    kari.evaluate("go('outreach')");kari.locator('[data-country=POL]').click(force=True);assert 'Deals:' in kari.locator('#map-sales299').inner_text()
    martyna=page('Martyna');assert martyna.evaluate("s.tasks[0].priority==='P1'&&resolveStatus299('Review')!==''&&!!resolveCat297('Web')")
    # Confirm true two-way editing, status transitions, safe category/status deletion.
    kari.evaluate("openScope28('all');manage299('category')")
    web=kari.locator('.manage299 [data-meta]').filter(has=kari.locator('input[value=Web]'))
    web.locator('[data-en]').fill('Web studio');web.locator('[data-pl]').fill('Studio WWW');web.locator('[data-color]').fill('#445566');web.get_by_role('button',name='Save').click();saved()
    assert kari.evaluate("resolveCat297('Web studio')===s.tasks[0].category")
    kari.evaluate("closeModal();openScope28('all')")
    kari.evaluate("move28(s.tasks[0].id,resolveStatus299('Review'))");saved()
    assert kari.evaluate("lane28(s.tasks[0])===resolveStatus299('Review')")
    kari.evaluate("manage299('status')")
    review=kari.locator('.manage299 [data-meta]').filter(has=kari.locator('input[value=Review]'))
    review.locator('[data-en]').fill('Ready for review');review.locator('[data-pl]').fill('Do przeglądu');review.get_by_role('button',name='Save').click();saved()
    assert kari.evaluate("laneName28(lane28(s.tasks[0]))==='Ready for review'")
    ready=kari.locator('.manage299 [data-meta]').filter(has=kari.locator('input[value="Ready for review"]'))
    ready.get_by_role('button',name='Delete').click();saved();assert kari.evaluate("lane28(s.tasks[0])==='todo'")
    kari.evaluate("closeModal();manage299('category')")
    web=kari.locator('.manage299 [data-meta]').filter(has=kari.locator('input[value="Web studio"]'))
    web.get_by_role('button',name='Delete').click();saved();assert kari.evaluate("s.tasks[0].category==='admin'&&!resolveCat297('Web studio')")
    # Actual project-board task editing stays on the same task ID.
    kari.evaluate("closeModal();openScope28('p:'+s.projects[0].id)")
    kari.locator('#task-'+task['id']).locator('select[aria-label=Priority]').select_option('P3');saved();assert kari.evaluate("s.tasks.find(t=>t.id==='"+task['id']+"').priority==='P3'")
    kari.evaluate("openScope28('all');taskView28='list';renderContent()")
    assert kari.locator('#task-'+task['id']).locator('select[aria-label=Priority]').input_value()=='P3'
    # Country-specific deal with a known paid invoice. DACH without country is excluded.
    kari.evaluate("go('outreach');s.deals.push({id:'test-country',company:'Test Poland',market:'PL',stage:'Closed Won',value:800});s.invoices.push({id:'test-paid',dealId:'test-country',company:'Test Poland',status:'Paid',value:400});renderContent()")
    kari.locator('[data-country=POL]').click(force=True);assert '800' in kari.locator('#map-sales299').inner_text() and '400' in kari.locator('#map-sales299').inner_text()
    kari.locator('[data-country=NOR]').click(force=True);assert 'Deals: 0' in kari.locator('#map-sales299').inner_text()
    kari.locator('#top .lang button').filter(has_text='PL').click();assert kari.evaluate("s.lang==='PL'")
    assert kari.evaluate("getLocal27(prefKey27()).lang==='PL'")
    assert not errors,errors
    print('PASS: EN/PL, category/status creation, custom status parser, inline priority/status, project promotion, map country selection, shared persistence');browser.close()
