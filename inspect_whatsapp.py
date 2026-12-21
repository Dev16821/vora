import sys
sys.path.insert(0, r'C:\Users\Deviprasad\Desktop\projects\VORA')

from backend.engines.computer_use import elements

controls = elements.find_elements({'control_type': None}, window_title='WhatsApp') if False else None

import uiautomation as auto

window = auto.WindowControl(searchDepth=1, SubName='WhatsApp')
if not window.Exists(1):
    print('WhatsApp window not found')
    raise SystemExit(0)

count = 0
for control in window.GetChildren():
    stack = [control]
    while stack and count < 80:
        c = stack.pop(0)
        try:
            print(f"{c.ControlTypeName:22} name={c.Name[:50]!r:52} auto={c.AutomationId!r}")
        except Exception as exc:
            print('err', exc)
        count += 1
        try:
            stack.extend(c.GetChildren())
        except Exception:
            pass
