import html as html_lib
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))

from backend.app import create_app
from backend.app.extensions import db
from backend.app.services.seed_service import seed_environment


class WareSotUnifiedWorkspaceTests(unittest.TestCase):
    """Verify the 8 unified workspaces, legacy routes, real auth flows, and DB persistence."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        db_path = os.path.join(self._tmpdir.name, 'test_routes.db')
        self.app = create_app(
            'testing',
            {
                'SQLALCHEMY_DATABASE_URI': f'sqlite:///{db_path}',
                'UPLOAD_FOLDER': os.path.join(self._tmpdir.name, 'uploads'),
            },
        )
        with self.app.app_context():
            db.create_all()
            seed_environment()
        self.client = self.app.test_client()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
        self._tmpdir.cleanup()

    def test_eight_primary_workspaces_guest_and_authenticated(self):
        workspaces = [
            ('/', 'Software delivery, engineered for enterprise scale.'),
            ('/auth', 'WareSot Identity Portal'),
            ('/admin', 'Command & Analytics Center'),
            ('/client', 'Client & Commercial Workspace'),
            ('/projects', 'Projects & Delivery Studio'),
            ('/developer', 'Engineering & QA Cockpit'),
            ('/operations', 'Cloud Ops, SLA & Billing Hub'),
            ('/account', 'Account & Notifications'),
        ]
        # Guest checks: no fake logged-in user and clear Sign In / Sign Up links
        for route, marker in workspaces:
            with self.subTest(state='guest', route=route):
                resp = self.client.get(route)
                self.assertEqual(resp.status_code, 200)
                text = resp.get_data(as_text=True)
                self.assertIn('Space+Grotesk', text)
                self.assertIn('Instrument+Sans', text)
                self.assertNotIn('JetBrains+Mono', text)
                self.assertNotIn('font-monospace', text)
                self.assertNotIn('NX-104 ·', text)
                self.assertNotIn('WareSoft', text)
                self.assertIn('WareSot', text)
                self.assertIn('logo.svg', text)
                self.assertIn('data-bs-theme="light"', text)
                self.assertIn('ws-header-pill', text)
                self.assertIn('name="csrf-token"', text)
                self.assertNotIn('>Login<', text)
                self.assertNotIn('password123', text)
                self.assertNotIn('Ari Prakash', text)
                self.assertIn(marker, html_lib.unescape(text))
                if route in ('/', '/auth'):
                    self.assertIn('Contact us', text)
                    self.assertNotIn('workspaceCmdInput', text)
                    if route == '/':
                        self.assertIn('href="/auth"', text)
                    else:
                        self.assertIn('Forgot password?', text)
                        self.assertIn('Sign up', text)
                else:
                    self.assertIn('href="/auth"', text)
                    self.assertIn('Sign In', text)
                    self.assertIn('Sign Up', text)
                    self.assertIn('workspaceCmdInput', text)

        # Authenticated checks: register new user -> login -> real user appears across pages
        reg = self.client.post(
            '/api/v1/auth/register',
            json={
                'email': 'real.user@acme.dev',
                'password': 'StrongPassword#2026',
                'full_name': 'Jordan Lee',
                'organization_name': 'Acme Cloud',
                'role': 'project_manager',
            },
        )
        self.assertEqual(reg.status_code, 201)
        login_resp = self.client.post(
            '/api/v1/auth/login',
            json={'email': 'real.user@acme.dev', 'password': 'StrongPassword#2026'},
        )
        self.assertEqual(login_resp.status_code, 200)

        for route, marker in workspaces:
            with self.subTest(state='authenticated', route=route):
                resp = self.client.get(route)
                self.assertEqual(resp.status_code, 200)
                text = resp.get_data(as_text=True)
                self.assertIn(marker, html_lib.unescape(text))
                self.assertIn('Jordan Lee', text)
                self.assertIn('Sign Out', text)
                self.assertIn('href="/auth"', text)

    def test_legacy_routes_and_tab_parameters(self):
        legacy_routes = [
            '/about', '/services', '/portfolio', '/contact', '/careers',
            '/login', '/register', '/forgot-password', '/profile',
            '/admin/users', '/admin/clients', '/admin/analytics',
            '/client/profile', '/requirements/submit', '/requirements',
            '/requirements/1041', '/quotations', '/quotations/1041',
            '/quotations/1041/approval', '/projects/101', '/projects/101/kanban',
            '/projects/101/milestones', '/projects/101/tasks', '/projects/101/team',
            '/developer/github', '/qa', '/qa/bugs', '/qa/test-cases',
            '/deployment', '/deployment/releases', '/maintenance', '/maintenance/3041',
            '/billing', '/billing/2048', '/notifications',
        ]
        for route in legacy_routes:
            with self.subTest(route=route):
                resp = self.client.get(route)
                self.assertEqual(resp.status_code, 200, f'Legacy route {route} failed')

    def test_static_images_and_logo_available(self):
        for asset in ['logo.svg', 'platform-architecture.jpg', 'sprint-workflow.jpg', 'cloud-vault.jpg']:
            with self.subTest(asset=asset):
                resp = self.client.get(f'/static/images/{asset}')
                self.assertEqual(resp.status_code, 200)
                resp.close()

    def test_real_auth_and_database_apis(self):
        # Passwordless / empty login must fail
        self.assertEqual(self.client.post('/api/auth/login', json={'email': 'pm@waresot.dev'}).status_code, 400)
        self.assertEqual(self.client.post('/api/auth/login', json={}).status_code, 400)

        # Unauthenticated mutations rejected cleanly
        self.assertEqual(self.client.post('/api/requirements', json={'title': 'Unauth RFP'}).status_code, 401)
        self.assertEqual(self.client.post('/api/deployment/trigger', json={'environment': 'staging'}).status_code, 401)

        # Public brief submission persists to DB
        brief = self.client.post(
            '/api/public/brief',
            json={
                'name': 'Alex Rivera',
                'email': 'alex@softwarecorp.io',
                'overview': 'Build multi-tenant SaaS subscription engine and API portal.',
            },
        )
        self.assertEqual(brief.status_code, 201)
        self.assertTrue(brief.get_json()['success'])

        # Real authentication with seeded PM
        login = self.client.post(
            '/api/auth/login',
            json={'email': 'pm@waresot.dev', 'password': 'password123'},
        )
        self.assertEqual(login.status_code, 200)

        # Authenticated reads & writes hit real SQLite tables
        self.assertEqual(self.client.get('/api/requirements').status_code, 200)
        req_create = self.client.post('/api/requirements', json={'title': 'Live API Persistence Test'})
        self.assertEqual(req_create.status_code, 201)
        self.assertEqual(self.client.get('/api/kanban/tasks').status_code, 200)
        self.assertEqual(self.client.post('/api/deployment/trigger', json={'environment': 'staging'}).status_code, 200)
        self.assertEqual(self.client.post('/api/auth/logout').status_code, 200)


if __name__ == '__main__':
    unittest.main()
