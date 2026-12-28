# Локальный Moodle для DefendCode

Учебный стенд, не конфигурация публичного сервера.

Исходники Moodle закреплены тегом v4.5.17.
Коммит записан в moodle-local-version.txt.
Digest скачанных образов записаны в moodle-local-images.txt.

Подготовка:
python3 scripts/prepare_moodle_local.py

Запуск:
sh scripts/moodle-local.sh up -d

Состояние:
sh scripts/moodle-local.sh ps

Остановка без удаления данных:
sh scripts/moodle-local.sh stop

Адрес в браузере:
http://127.0.0.1:8100

Адрес Moodle для контейнера backend:
http://host.docker.internal:8100

Moodle использует отдельные PostgreSQL и Docker-тома.
Исходники и локальные настройки находятся в .local/moodle
и не включаются в Git. Основная база DefendCode не используется.

После установки вручную создаются демонстрационный курс
DEFENDCODE-DEMO и пользователь defendcode_service.
Пользователь зачисляется в курс и получает отдельную
системную роль с разрешением webservice/rest:use.

Внешний сервис разрешает только:
- core_webservice_get_site_info;
- core_enrol_get_users_courses.

Сервис ограничивается авторизованным пользователем.
Токен задаётся через scripts/configure_moodle.py.
После изменения .env пересоздаётся backend.

Стенд предназначен только для искусственных учебных данных.
Исходящие письма отключены.
Токены, пароли, дампы и .local в Git не добавляются.
Не выполнять down -v для сохранения установленного Moodle.

Moodle распространяется на условиях исходного проекта.
Источник: https://github.com/moodle/moodle
Лицензионные файлы сохраняются в скачанном исходном дереве.

Проверка соединения и чтение курсов не равнозначны
реализованной передаче оценок.
