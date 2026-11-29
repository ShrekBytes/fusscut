# Office Portal: My day spike

Django + htmx build of the prototype's My day page, to judge the stack. Only My day works; other pages are placeholders.

```sh
cd ~/Documents/company/projectx
.venv/bin/python app/manage.py seed        # reset to sample data (wipes the database)
.venv/bin/python app/manage.py runserver 127.0.0.1:8765
.venv/bin/python app/manage.py test core   # privacy, flow and rule tests
```

Open http://127.0.0.1:8765 and sign in with password `officeportal` as `farhan@company.example` (employee; also nadia@, tanvir@), `walid@company.example` (super admin, logs work) or `kamal@company.example` (admin, does not log work, so only a placeholder page).

- `core/scope.py`: the only place that decides who sees or changes what. Views never query models directly.
- `core/rules.py`: calendar, time parsing, lock rule.
- `static/css/app.css`: the only stylesheet. `DESIGN.md` tokens as custom properties, then one rule set per component (phone variants inside each component's section). Every font size is a `--t-*` token. `core/tests/test_styles.py` checks that task colours from the server exist as tokens.
- Production: Gunicorn behind Cloudflare Tunnel; set `PORTAL_DEBUG=0`, `PORTAL_SECRET_KEY`, `PORTAL_HOSTS`.
