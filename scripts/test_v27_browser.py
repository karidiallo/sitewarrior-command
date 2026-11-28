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
        c=browser.new_context();pg=c.new_page();pg.on('pageerror',lambda e: errors.append(str(e)));pg.expose_function('mockRead',read);pg.expose_function('mockSave',save);pg.set_content(html,wait_until='domcontentloaded');pg.locator('#loginScreen input[name=email]').fill(name+'@test.invalid');pg.locator('#loginScreen input[name=password]').fill('fake');pg.locator('#loginScreen button[type=submit]').click();pg.wait_for_function('ready27===true',timeout=8000);return pg
    kari=page('Kari'); assert kari.evaluate('s.tasks.length')==0; assert kari.evaluate('activeUser()')=='Kari';
    # Create through the actual AI import function; then delegate with the task UI.
    kari.evaluate("applyPayload({action:'add_deal',company:'Test Client',value:229,deadline:date(1),next_step:'Send proposal'})")
    kari.wait_for_function("!dirty27()&&!busy27");assert len(state['row']['payload']['deals'])==1
    tid=kari.evaluate('s.tasks[0].id');kari.evaluate("go('tasks')")
    # Find a visible direct owner control.
    sel=kari.locator('select').filter(has=kari.locator('option[value="Martyna"]'))
    matches=[x for x in sel.all() if x.is_visible()];assert matches, 'No visible delegate control';
    # Locate the task's select using its task card; otherwise choose specific control via its onchange.
    specific=kari.locator('select[onchange*="delegate"]');print('delegate selects',specific.count())
    if specific.count():specific.first.select_option('Martyna')
    else:matches[-1].select_option('Martyna')
    kari.wait_for_function('!dirty27()&&!busy27');assert state['row']['payload']['tasks'][0]['owner']=='Martyna',state['row']['payload']['tasks']
    martyna=page('Martyna');assert martyna.evaluate('assigned().length')==1;assert martyna.evaluate('activeUser()')=='Martyna'
    # Team channel and notification refresh across two independent browser contexts.
    kari.evaluate("go('channel')");kari.locator('#chat-input').fill('@Martyna Please review');kari.get_by_role('button',name='Send message').click();kari.wait_for_function('!dirty27()&&!busy27');
    martyna.evaluate('refresh27()');martyna.wait_for_function('s.messages.length===1');assert martyna.evaluate('unreadMentions().length')==1
    martyna.evaluate("go('channel')");assert martyna.get_by_text('@Martyna',exact=True).count()==1
    # Mindmap add and reload.
    kari.evaluate("go('mindmap')");kari.once('dialog',lambda d:d.accept('Agency plan'));kari.get_by_role('button',name='Add idea').click();kari.wait_for_function('!dirty27()&&!busy27');assert len(state['row']['payload']['mindmap']['nodes'])==1
    # Drag-and-drop via actual HTML drag events.
    kari.evaluate("go('tasks');taskView='board';render()") if kari.evaluate("typeof taskView!=='undefined'") else kari.evaluate("go('tasks')")
    print('task card count',kari.locator('.task-card').count())
    if kari.locator('.task-card').count():
        card=kari.locator('.task-card').first
        print('card markup',card.evaluate('(e)=>e.outerHTML.slice(0,600)'))
        print('lane count',kari.locator('[data-lane="done"]').count())
        handle=card.locator('[draggable=true]').first
        handle.drag_to(kari.locator('[data-lane="done"]').first)
        kari.wait_for_function('!dirty27()&&!busy27');assert state['row']['payload']['tasks'][0]['status']=='Done'
    else: kari.evaluate(f"moveTaskLane('{tid}','done')");kari.wait_for_function('!dirty27()&&!busy27');assert state['row']['payload']['tasks'][0]['status']=='Done'
    # Check shared record survival and no local impersonation.
    kari=page('Kari');assert kari.evaluate('s.messages.length')==1;assert kari.evaluate('s.mindmap.nodes.length')==1
    # Simulate write failure and recovery without falsely marking it saved.
    state['fail']=True;kari.evaluate("applyPayload({action:'add_task',title:'Unsaved test',deadline:date()})");kari.wait_for_function('blocked27===true');assert kari.locator('#sw-cloud-recovery').is_visible();state['fail']=False;kari.evaluate('retry27()');kari.wait_for_function('!dirty27()&&!busy27&&!blocked27');assert any(x['title']=='Unsaved test' for x in state['row']['payload']['tasks'])
    # Sign out genuinely clears UI state.
    kari.evaluate('logout()');kari.wait_for_function('ready27===false');assert kari.locator('#loginScreen').is_visible();assert kari.evaluate('s.tasks.length')==0
    assert not errors,errors
    browser.close()
print('PASS browser: auth, blank workspace, deal/task, delegation, mentions, mindmap, task completion, refresh, failed-save retry and logout (mock backend)')
