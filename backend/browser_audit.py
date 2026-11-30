from playwright.sync_api import sync_playwright
from pathlib import Path
import json, time, urllib.request
base='http://localhost:8765'; out=Path('extended_evidence'); results=[]
with sync_playwright() as p:
 browser=p.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox'])
 for width,height in [(1280,900),(390,844),(375,812)]:
  page=browser.new_page(viewport={'width':width,'height':height}); errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  def task(name,fn):
   t=time.perf_counter()
   try: fn(); results.append(dict(width=width,task=name,passed=True,ms=round((time.perf_counter()-t)*1000)))
   except Exception as e: results.append(dict(width=width,task=name,passed=False,error=str(e)[:400]))
  try: page.goto(base);page.locator('#count').wait_for()
  except Exception as e:
   results.append(dict(width=width,task='Browser navigation',passed=False,error=str(e)[:400]));page.close();continue
  def layout(): assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
  task('Home fits viewport',layout)
  def register():
   page.locator('#signin-btn').click(); f=page.locator('#register-form'); f.locator('[name=student_id]').fill('BROWSER'+str(width)+str(int(time.time())));f.locator('[name=display_name]').fill('Synthetic student');f.locator('[name=password]').fill('example-password-123');f.locator('button').click();page.get_by_text('Signed in as Synthetic student').wait_for(timeout=5000)
  task('Register via interface',register)
  def publish():
   page.locator((' .desktop-nav' if width>600 else '.mobile-nav')+' button').nth(1).click();f=page.locator('#listing-form');f.locator('[name=title]').fill('Browser bicycle '+str(width));f.locator('[name=description]').fill('Synthetic listing');f.locator('[name=price]').fill('20');f.locator('button[type=submit]').click();page.get_by_text('New listing published.').wait_for(timeout=5000)
  task('Publish sale listing',publish)
  def search():
   page.locator('#query').fill('Browser bicycle '+str(width));page.locator('#cards').get_by_text('Browser bicycle '+str(width),exact=True).wait_for(timeout=5000);page.locator('#cards').get_by_text('Browser bicycle '+str(width),exact=True).click();page.locator('#detail-modal.visible').wait_for();page.locator('#detail-modal .close').click()
  task('Find and open listing',search)
  task('No uncaught browser errors',lambda: (_ for _ in ()).throw(AssertionError(errors)) if errors else None)
  page.screenshot(path=str(out/f'browser_{width}.png'),full_page=True);page.close()
 browser.close()
(out/'browser_results.json').write_text(json.dumps(results,indent=2));print(json.dumps(results,indent=2))
