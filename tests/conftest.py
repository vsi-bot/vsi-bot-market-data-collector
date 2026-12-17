import os
import sys
import tempfile

os.environ["COLLECTOR_LOCAL_DRIVE"] = tempfile.mkdtemp(prefix="mdc_drive_")
os.environ["DISCORD_WEBHOOK_COLLECTOR"] = ""
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
