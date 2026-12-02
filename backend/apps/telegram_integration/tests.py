import uuid
from datetime import timedelta
from django.db import IntegrityError, transaction
from django.test import TestCase
from apps.academic_test_support import AcademicFixtures


class TelegramSchemaTests(AcademicFixtures, TestCase):
    def test_active_binding_unique_both_sides(self):
        self.make_binding()
        for values in ({"telegram_user_id":100000002,"chat_id":100000002},{"account":self.other_customer}):
            with self.subTest(values=values),self.assertRaises(IntegrityError),transaction.atomic():self.make_binding(**values)

    def test_revoked_binding_does_not_block_new_binding(self):
        now=self.now+timedelta(seconds=1)
        self.make_binding(created_at=self.now,revoked_at=now);self.make_binding()

    def test_private_chat_positive_equal_and_revocation_time(self):
        for values in ({"telegram_user_id":0,"chat_id":0},{"chat_id":-1},{"chat_id":100000002},{"revoked_at":self.now-timedelta(days=1)}):
            with self.subTest(values=values),self.assertRaises(IntegrityError),transaction.atomic():self.make_binding(**values)

    def test_link_token_hash_unique_and_no_raw_token_field(self):
        token=self.make_link_token()
        self.assertNotIn("token",[f.name for f in type(token)._meta.fields])
        with self.assertRaises(IntegrityError),transaction.atomic():self.make_link_token(token_hash=token.token_hash)

    def test_link_token_validity(self):
        for values in ({"token_hash":"x"*64},{"created_at":self.now,"expires_at":self.now},{"used_at":self.now-timedelta(days=1)},{"used_at":self.now+timedelta(days=1)}):
            with self.subTest(values=values),self.assertRaises(IntegrityError),transaction.atomic():self.make_link_token(**values)

    def test_notification_dedup_and_new_deadline_allowed(self):
        binding=self.make_binding();notice=self.make_notification(binding=binding)
        with self.assertRaises(IntegrityError),transaction.atomic():self.make_notification(binding=binding)
        self.make_notification(binding=binding,deadline_at=notice.deadline_at+timedelta(days=30))

    def test_notification_status_attempt_limit_and_sent_fields(self):
        binding=self.make_binding()
        for values in ({"status":"bad"},{"type":"other"},{"attempts":4},{"status":"sent"},{"sent_at":self.now},{"attempted_at":self.now-timedelta(days=1)}):
            with self.subTest(values=values),self.assertRaises(IntegrityError),transaction.atomic():self.make_notification(binding=binding,**values)

    def test_action_key_unique_and_callback_fits_telegram_limit(self):
        binding=self.make_binding();action=self.make_action(binding=binding)
        self.assertEqual(len(("ext:"+action.pk.hex).encode("ascii")),36)
        with self.assertRaises(IntegrityError),transaction.atomic():self.make_action(binding=binding,payment_key=action.payment_key)

    def test_action_states_and_deadline(self):
        binding=self.make_binding()
        for values in ({"status":"bad"},{"status":"accepted"},{"amount":"0"},{"created_at":self.now,"expires_at":self.now},{"used_at":self.now}):
            with self.subTest(values=values),self.assertRaises(IntegrityError),transaction.atomic():self.make_action(binding=binding,**values)
