"""POSIX runtime tests + mocked Windows ACL invocation, never a Windows claim."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

spec=importlib.util.spec_from_file_location('demo_private_test_module',Path(__file__).resolve().parents[2]/'backend/apps/demo_private.py')
private=importlib.util.module_from_spec(spec);spec.loader.exec_module(private)


class PrivatePathTests(unittest.TestCase):
    def test_posix_new_paths_are_private_existing_public_path_is_not_rewritten(self):
        if os.name=='nt':self.skipTest('POSIX permissions')
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'private';private.ensure_private_directory(path)
            self.assertEqual(path.stat().st_mode&0o777,0o700)
            path.chmod(0o755)
            with self.assertRaises(private.PrivatePathError):private.ensure_private_directory(path)
            self.assertEqual(path.stat().st_mode&0o777,0o755)

    def test_new_file_restricted_before_data_and_fd_identity_checked(self):
        if os.name=='nt':self.skipTest('POSIX setup; Windows ACL invocation mocked below')
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'manifest.json'
            fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_EXCL,0o600)
            try:
                private.secure_new_file(path,descriptor=fd)
                os.write(fd,b'private-data')
                private.verify_private_file(path,descriptor=fd,max_bytes=100)
                self.assertEqual(path.stat().st_mode&0o777,0o600)
                replacement=Path(root)/'replacement';replacement.write_text('different');replacement.chmod(0o600)
                os.replace(replacement,path)
                with self.assertRaises(private.PrivatePathError):private.verify_private_file(path,descriptor=fd)
            finally:os.close(fd)

    def test_secure_new_file_refuses_existing_contents(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'manifest';path.write_text('existing-user-data')
            with self.assertRaises(private.PrivatePathError):private.secure_new_file(path)
            self.assertEqual(path.read_text(),'existing-user-data')

    def test_symlink_rejected_without_modifying_target(self):
        if os.name=='nt':self.skipTest('symlink privileges require Windows runtime')
        with tempfile.TemporaryDirectory() as root:
            target=Path(root)/'target';target.write_text('unchanged');target.chmod(0o600)
            link=Path(root)/'link';link.symlink_to(target)
            with self.assertRaises(private.PrivatePathError):private.verify_private_file(link)
            self.assertEqual(target.read_text(),'unchanged')

    def test_windows_uses_constant_script_and_path_only_via_scrubbed_env(self):
        path=Path("C:/demo/a'; Write-Output injected; #/credentials.json")
        with patch.dict(os.environ,{'SystemRoot':'C:/Windows','PATH':'C:/bin','TEMP':'C:/Temp',
                'DB_PASSWORD':'private-db','DJANGO_SECRET_KEY':'private-django','DADATA_API_KEY':'private-dadata',
                'TELEGRAM_BOT_TOKEN':'private-bot'},clear=True), \
                patch.object(private.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout='PRIVATE_OK\n')) as run:
            private._windows_acl(path,kind='file')
        args=run.call_args.args[0];kwargs=run.call_args.kwargs
        self.assertNotIn(str(path),' '.join(args))
        self.assertEqual(kwargs['env']['BERI_PRIVATE_PATH'],str(path))
        self.assertEqual(kwargs['env']['BERI_PRIVATE_OPERATION'],'verify')
        self.assertFalse(kwargs['shell'])
        self.assertNotIn('-ExecutionPolicy',args)
        for key in ['DB_PASSWORD','DJANGO_SECRET_KEY','DADATA_API_KEY','TELEGRAM_BOT_TOKEN']:
            self.assertNotIn(key,kwargs['env'])
        self.assertIn('Set-Acl -LiteralPath $path',args[-1])
        self.assertIn("if ($operation -eq 'protect-new')",args[-1])

    def test_windows_acl_failures_are_closed_and_never_echo_raw_error(self):
        for result in [SimpleNamespace(returncode=1,stdout='private-token-in-provider-output'),
                       SimpleNamespace(returncode=0,stdout='unexpected-output')]:
            with patch.object(private.subprocess,'run',return_value=result):
                with self.assertRaises(private.PrivatePathError) as error:private._windows_acl(Path('private'),kind='directory')
                self.assertNotIn('private-token',str(error.exception))
        with patch.object(private.subprocess,'run',side_effect=subprocess.TimeoutExpired('not-printed',20)):
            with self.assertRaises(private.PrivatePathError):private._windows_acl(Path('private'),kind='file')

    def test_windows_network_path_is_rejected_before_acl_or_file_access(self):
        with patch.object(private,'_is_windows',return_value=True),patch.object(private,'_windows_acl') as acl:
            with self.assertRaises(private.PrivatePathError) as error:private.verify_private_file(Path(r'\\server\share\manifest'))
            self.assertIn('local',str(error.exception));acl.assert_not_called()

    def test_windows_existing_file_verifies_without_protection_mode(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'manifest';path.write_text('existing')
            with patch.object(private,'_is_windows',return_value=True),patch.object(private,'_windows_acl') as acl:
                private.verify_private_file(path)
                acl.assert_called_once_with(path,kind='file')
            self.assertEqual(path.read_text(),'existing')


if __name__=='__main__':unittest.main()
