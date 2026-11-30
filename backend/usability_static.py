from bs4 import BeautifulSoup
from pathlib import Path
import json
s=BeautifulSoup(Path('../frontend/standalone/index.html').read_text(),'html.parser'); js=Path('../frontend/standalone/app.js').read_text(); css=Path('../frontend/standalone/styles.css').read_text()
checks={'registration form':bool(s.select_one('#register-form')),'search field':bool(s.select_one('#query')),'listing form':bool(s.select_one('#listing-form')),'mobile navigation':bool(s.select_one('.mobile-nav')),'responsive CSS':'@media' in css,'purchase action':'function buy()' in js,'booking action':'function book()' in js,'activity and wallet':bool(s.select_one('#activity #ledger'))}
Path('extended_evidence/usability_static.json').write_text(json.dumps(checks,indent=2));print(checks)
