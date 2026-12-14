from django.contrib.auth.base_user import BaseUserManager

from .validators import normalize_phone


class AccountManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, phone, password, account_type, status):
        user = self.model(phone=normalize_phone(phone), account_type=account_type, status=status)
        user.set_password(password)
        user.full_clean(validate_unique=False)
        user.save()
        return user

    def create_superuser(self, phone, password, account_type, status):
        if not password:
            raise ValueError("Администратору нужен пароль.")
        user = self.model(phone=normalize_phone(phone), account_type=account_type, status=status,
                          is_superuser=True, is_staff=True)
        user.set_password(password)
        user.full_clean()
        user.save()
        return user
