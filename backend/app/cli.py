
import argparse
import getpass
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.security import hash_password
from app.database import SessionLocal
from app.models import Role, User


email_validator = TypeAdapter(EmailStr)


def create_admin() -> int:
    print("Первоначальная настройка администратора DefendCode")
    print("-" * 48)

    raw_email = input("Email администратора: ").strip()

    try:
        email = str(
            email_validator.validate_python(raw_email)
        ).lower()
    except ValidationError:
        print("Ошибка: указан некорректный email.")
        return 1

    full_name = " ".join(
        input("Имя администратора: ").split()
    )

    if not 2 <= len(full_name) <= 150:
        print("Ошибка: имя должно содержать от 2 до 150 символов.")
        return 1

    password = getpass.getpass("Пароль администратора: ")

    if not 12 <= len(password) <= 128:
        print("Ошибка: пароль должен содержать от 12 до 128 символов.")
        return 1

    password_confirmation = getpass.getpass(
        "Повторите пароль: "
    )

    if password != password_confirmation:
        print("Ошибка: пароли не совпадают.")
        return 1

    with SessionLocal() as db:
        try:
            admin_role = db.scalar(
                select(Role).where(Role.name == "admin")
            )

            if admin_role is None:
                print("Ошибка: роль admin отсутствует в базе данных.")
                return 1

            existing_admin = db.scalar(
                select(User.id)
                .join(Role, User.role_id == Role.id)
                .where(Role.name == "admin")
                .limit(1)
            )

            if existing_admin is not None:
                print(
                    "Создание отменено: администратор "
                    "уже существует."
                )
                return 1

            existing_user = db.scalar(
                select(User.id).where(User.email == email)
            )

            if existing_user is not None:
                print(
                    "Ошибка: пользователь с таким email "
                    "уже существует."
                )
                return 1

            admin = User(
                email=email,
                full_name=full_name,
                password_hash=hash_password(password),
                role_id=admin_role.id,
            )

            db.add(admin)
            db.commit()
            db.refresh(admin)

            print("\nАдминистратор успешно создан.")
            print(f"ID: {admin.id}")
            print(f"Email: {admin.email}")
            print(f"Роль: admin")

            return 0

        except IntegrityError:
            db.rollback()
            print(
                "Ошибка: конфликт данных при создании "
                "администратора."
            )
            return 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Утилиты управления DefendCode"
    )

    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
    )

    subparsers.add_parser(
        "create-admin",
        help="Создать первого администратора",
    )

    args = parser.parse_args()

    if args.command == "create-admin":
        return create_admin()

    return 1


if __name__ == "__main__":
    sys.exit(main())
