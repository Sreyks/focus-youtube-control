import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import db
db.PATH = os.path.join(os.path.dirname(__file__), "..", "focus_test_api.db")

import api
api.app.run(host="0.0.0.0", port=5050)
