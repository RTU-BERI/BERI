"""Supervisor safety tests: no Django, Docker daemon or external services required."""
from pathlib import Path
import json
import os
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch, MagicMock

from scripts.demo import runtime


class LocalConfigTests(unittest.TestCase):
    def test_env_values_are_data_not_shell_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '.env'
            path.write_text('DEMO_PYTHON="/tmp/a path/python"\nVALUE=$(touch NEVER)\n# comment\n')
            self.assertEqual(runtime.read_env(path), {'DEMO_PYTHON': '/tmp/a path/python', 'VALUE': '$(touch NEVER)'})
            path.write_text('BAD KEY=x\n')
            with self.assertRaises(runtime.DemoError):
                runtime.read_env(path)

    def test_env_unclosed_quotes_fail_without_printing_value(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '.env'
            path.write_text('SECRET="do-not-print-this\n')
            with self.assertRaises(runtime.DemoError) as error:
                runtime.read_env(path)
            self.assertNotIn('do-not-print-this', str(error.exception))

    def test_nonregular_state_is_rejected_before_opening_a_fifo(self):
        if not hasattr(os,'mkfifo'):self.skipTest('POSIX FIFO check')
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'state.json';os.mkfifo(path,mode=0o600)
            self.assertIsNone(runtime.load_json(path))

    def test_private_state_is_atomic_and_private(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'state.json'
            runtime.private_json(path, {'phase': 'starting'})
            runtime.private_json(path, {'phase': 'running'})
            self.assertEqual(json.loads(path.read_text()), {'phase': 'running'})
            self.assertEqual(list(Path(directory).glob('*.tmp')), [])
            if os.name != 'nt':
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_runtime_cannot_publish_control_secret_under_frontend_public(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root/'.env.demo').write_text('DEMO_RUNTIME_DIR=frontend/public/runtime\n')
            with patch.object(runtime, 'ROOT', root):
                with self.assertRaises(runtime.DemoError):runtime.Config()
            self.assertFalse((root/'frontend').exists())

    def test_python_symlink_keeps_venv_path(self):
        if os.name == 'nt':
            self.skipTest('symlink creation needs separate Windows privilege')
        with tempfile.TemporaryDirectory() as directory:
            interpreter = Path(directory) / 'venv/bin/python'
            interpreter.parent.mkdir(parents=True)
            interpreter.symlink_to(Path(runtime.sys.executable))
            config = runtime.Config.__new__(runtime.Config)
            config.local = {'DEMO_PYTHON': str(interpreter)}
            config.backend = {}
            config.capture = lambda args: '3.13\n'
            config.discover_python()
            self.assertEqual(config.python, str(interpreter))
            self.assertNotEqual(config.python, str(interpreter.resolve()))

    def test_port_check_does_not_terminate_occupant(self):
        with socket.socket() as occupant:
            occupant.bind(('127.0.0.1', 0))
            self.assertFalse(runtime.port_free(occupant.getsockname()[1]))
            self.assertGreater(occupant.fileno(), -1)

    def test_listener_with_reuseaddr_is_still_occupied(self):
        with socket.socket() as occupant:
            occupant.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            occupant.bind(('127.0.0.1',0));occupant.listen(1)
            self.assertFalse(runtime.port_free(occupant.getsockname()[1]))
            self.assertGreater(occupant.fileno(),-1)

    def test_recent_accepted_connection_does_not_prevent_posix_restart(self):
        if os.name == 'nt':
            self.skipTest('POSIX TIME_WAIT reuse semantics; Windows uses exclusive bind')
        listener=socket.socket()
        listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        listener.bind(('127.0.0.1',0));listener.listen(1)
        port=listener.getsockname()[1]
        client=socket.create_connection(('127.0.0.1',port),timeout=2)
        accepted,_=listener.accept()
        try:
            # The server side actively closes an actual established connection,
            # leaving the just-stopped port in normal TCP shutdown/TIME_WAIT.
            accepted.shutdown(socket.SHUT_WR)
            self.assertEqual(client.recv(1),b'')
            client.close();accepted.close();listener.close()
            self.assertTrue(runtime.port_free(port))
        finally:
            client.close();accepted.close();listener.close()

    def test_container_validation_rejects_foreign_volume_and_port(self):
        config = runtime.Config.__new__(runtime.Config)
        config.project = 'beri-ac-test';config.volume = 'beri-ac-test_academic_postgres_data'
        config.port = 55434;config.backend = {'DB_USER': 'academic_user'}
        container = {'Config': {'Labels': {'com.docker.compose.project': config.project, 'com.docker.compose.service': 'db'},
            'Env': ['POSTGRES_DB=beri_academic', 'POSTGRES_USER=academic_user']},
            'Mounts': [{'Type': 'volume', 'Name': config.volume, 'Destination': '/var/lib/postgresql/data'}],
            'HostConfig': {'PortBindings': {'5432/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '55434'}]}}}
        config.validate_container(container)
        container['Mounts'][0]['Name'] = 'main-user-data'
        with self.assertRaises(runtime.DemoError):config.validate_container(container)
        container['Mounts'][0]['Name'] = config.volume
        container['HostConfig']['PortBindings']['5432/tcp'][0]['HostIp'] = '0.0.0.0'
        with self.assertRaises(runtime.DemoError):config.validate_container(container)

    def test_bot_process_receives_only_bot_configuration_without_backend_secrets(self):
        base = {'PATH':'/usr/bin','HOME':'/synthetic/home','DB_PASSWORD':'private-db','DB_HOST':'127.0.0.1',
                'DJANGO_SECRET_KEY':'private-django','DADATA_API_KEY':'private-dadata',
                'PAYMENT_ADAPTER':'test','AC_LESSOR_NAME':'private-party','TELEGRAM_BOT_TOKEN':'stale-token',
                'ANOTHER_API_TOKEN':'private-other'}
        bot = {'TELEGRAM_BOT_TOKEN':'synthetic-current-token','AC_BOT_SERVICE_TOKEN':'synthetic-service',
               'AC_BACKEND_URL':'http://127.0.0.1:8000'}
        env = runtime.bot_process_env(bot,base=base)
        self.assertEqual(env,{'PATH':'/usr/bin','HOME':'/synthetic/home','PYTHONUNBUFFERED':'1',**bot})
        frontend = runtime.public_process_env(base)
        self.assertEqual(frontend,{'PATH':'/usr/bin','HOME':'/synthetic/home'})

    def test_unknown_application_output_and_query_are_not_logged(self):
        self.assertIsNone(runtime.safe_output('provider token=secret and party John Doe'))
        self.assertIsNone(runtime.safe_output('Authorization: Bearer private-value'))
        self.assertEqual(runtime.safe_output('"GET /api/integrations/addresses/?query=private-address HTTP/1.1" 200 40'),
                         'http GET /api/integrations/addresses/ 200')
        self.assertEqual(runtime.safe_output('created=4 existing=0 busy=0 errors=0'), 'created=4 existing=0 busy=0 errors=0')


class TelegramIdentityTests(unittest.TestCase):
    token = '123456789:' + 'SyntheticTokenForUnitTests0000000'

    def test_missing_token_does_not_contact_telegram(self):
        with patch.object(runtime.urllib.request, 'build_opener') as opener:
            self.assertFalse(runtime.verify_telegram_identity('', 'BERI_academic_demo_bot'))
            opener.assert_not_called()

    def test_getme_checks_actual_username_and_bounded_response(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = json.dumps({'ok':True,'result':{'is_bot':True,'username':'BERI_academic_demo_bot'}}).encode()
        opener = MagicMock();opener.open.return_value=response
        with patch.object(runtime.urllib.request,'build_opener',return_value=opener):
            self.assertTrue(runtime.verify_telegram_identity(self.token,'BERI_academic_demo_bot'))
            self.assertFalse(runtime.verify_telegram_identity(self.token,'Another_academic_bot'))
            response.read.assert_called_with(65537)

    def test_provider_exception_containing_token_never_escapes(self):
        opener = MagicMock();opener.open.side_effect=OSError('private-token:' + self.token)
        with patch.object(runtime.urllib.request,'build_opener',return_value=opener):
            self.assertFalse(runtime.verify_telegram_identity(self.token,'BERI_academic_demo_bot'))


class OwnershipTests(unittest.TestCase):
    def config(self, directory):
        config = runtime.Config.__new__(runtime.Config)
        config.runtime = Path(directory);config.state_path = config.runtime/'state.json'
        config.lock = config.runtime/'launch.lock';config.project='beri-ac-test'
        config.backend={};config.container_started=False;config.container=None
        return config

    def test_real_control_handshake_proves_root_pid_and_run_id(self):
        with tempfile.TemporaryDirectory() as directory:
            supervisor = runtime.Supervisor(self.config(directory), 'owned-test-run')
            thread = threading.Thread(target=supervisor.control)
            thread.start()
            try:
                state = runtime.load_json(supervisor.config.state_path)
                response = runtime.request_control(state, 'status')
                self.assertEqual(response['pid'], os.getpid())
                self.assertEqual(response['run_id'], 'owned-test-run')
                wrong = {**state, 'pid': os.getpid()+1}
                self.assertIsNone(runtime.request_control(wrong, 'status'))
                self.assertIsNone(runtime.request_control({**state,'root':'/other/repository'}, 'status'))
                self.assertIsNotNone(runtime.request_control(state, 'stop'))
            finally:
                supervisor.stop_event.set();supervisor.control_closed.set();supervisor.server.close();thread.join(timeout=3)
            self.assertFalse(thread.is_alive())

    def test_stop_does_not_signal_unproven_live_pid(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(directory)
            runtime.private_json(config.state_path, {'phase':'running', 'pid':os.getpid(),'root':str(runtime.ROOT)})
            with patch.object(runtime, 'pid_alive', return_value=True), patch.object(runtime.Supervisor, 'terminate') as terminate:
                with self.assertRaises(runtime.DemoError):runtime.stop(config)
                terminate.assert_not_called()

    def test_stale_pid_stop_does_not_touch_containers_or_other_processes(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(directory)
            runtime.private_json(config.state_path, {'phase':'running','pid':123456789,'root':str(runtime.ROOT)})
            with patch.object(runtime, 'pid_alive', return_value=False), patch.object(runtime.Supervisor, 'terminate') as terminate:
                with self.assertRaises(runtime.DemoError):runtime.stop(config)
                terminate.assert_not_called()

    def test_incomplete_child_exit_retains_ownership_and_cannot_claim_stopped(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(directory);config.lock.mkdir(mode=0o700)
            runtime.private_json(config.lock/'owner.json', {'pid':os.getpid(),'run_id':'cleanup-test'})
            supervisor = runtime.Supervisor(config, 'cleanup-test')
            child = MagicMock();child.poll.return_value=None;child.pid=101
            supervisor.children['telegram']=child
            try:
                with patch.object(supervisor, 'terminate', side_effect=OSError('unconfirmed')):
                    self.assertFalse(supervisor.cleanup_once())
                self.assertEqual(supervisor.state['components']['telegram']['status'],'stop-incomplete')
                self.assertTrue(config.lock.exists())
                self.assertFalse(supervisor.state['cleanup_confirmed'])
            finally:supervisor.server.close()

    def test_database_stop_requires_actual_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(directory);config.container_started=True;config.container={'Id':'own-test-container'}
            config.docker='docker';config.inspect_container=lambda _: {'Id':'own-test-container','State':{'Running':True}}
            config.validate_container=lambda _:None;config.capture=lambda *args,**kwargs:''
            supervisor = runtime.Supervisor(config, 'cleanup-db-test')
            try:
                self.assertFalse(supervisor.cleanup_once())
                self.assertEqual(supervisor.state['components']['postgresql']['status'],'stop-incomplete')
                self.assertFalse(supervisor.state['cleanup_confirmed'])
            finally:supervisor.server.close()

    def test_unknown_http_path_never_leaks_personal_text(self):
        value=runtime.safe_output('"GET /private-John-Doe-address HTTP/1.1" 404 12')
        self.assertEqual(value,'http GET [redacted-route] 404')
        self.assertNotIn('John',value)

    def test_second_start_reuses_authenticated_supervisor(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self.config(directory)
            state = {'phase':'running','components':{}}
            with patch.object(runtime,'request_control',return_value=state), patch.object(runtime.subprocess,'Popen') as popen:
                self.assertEqual(runtime.start(config, object()),0)
                popen.assert_not_called()


if __name__ == '__main__':
    unittest.main()
