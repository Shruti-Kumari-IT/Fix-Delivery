# CityCare HMS (Hospital Management System)

Five services share one core:

    app/core/records.py   record factory used by every service (ids, timestamps, tags, alerts, audit)
    app/core/store.py     shared storage
    app/services/         patients, appointments, billing, lab, notifications
    app/main.py           HTTP API

    pip install -r requirements.txt
    uvicorn app.main:app --reload       # http://127.0.0.1:8000/docs
    pytest -q                           # 5 tests, all pass
