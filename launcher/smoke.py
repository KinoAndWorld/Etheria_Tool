import sys
from pathlib import Path
import win32gui, win32con, win32api
from PySide6.QtWidgets import QApplication
from etheria_tool.gui import Desktop, FEATURES, configure_application
from etheria_tool.automation.story import READY, BUNDLE
from etheria_tool.automation.maa_backend import Matcher
from etheria_tool.automation.campaign import Reader
from etheria_tool.automation import worker
from etheria_tool.vision import ASSETS
from p7.report import diagnose
from p2.ensemble import simulate
import cv2, numpy as np
assert win32gui and win32con and win32api and worker
assert callable(diagnose) and callable(simulate)
assert READY and ASSETS.exists()
assert all(Path(p).resolve().is_relative_to(Path.cwd()) for p in sys.path), sys.path
app=QApplication([])
configure_application(app)
window=Desktop(FEATURES)
assert window.pages.currentWidget() is window.features["story"]
story = window.features["story"]
if not any(story.settings.contains("story/" + key) for key in ("same", "adapt", "retryCount", "refillRepeat")):
    assert story.same.isChecked() and not story.adapt.isChecked()
    assert story.retry_count.value() == 3 and not story.item.isChecked()
    print("Default settings OK", flush=True)
assert window.export_logs.text() == "导出日志"
window.show()
app.processEvents()
print([window.nav.button(i).text() for i in range(2)], flush=True)
matcher=Matcher(BUNDLE)
a=np.full((50,180,3),255,np.uint8)
cv2.putText(a,'13-5-03',(2,38),cv2.FONT_HERSHEY_SIMPLEX,1.2,(0,0,0),2)
print("OCR",Reader().read(a,0),flush=True)
window.close()
