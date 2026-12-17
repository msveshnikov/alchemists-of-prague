# Заметки для агентов

## Завершение любой задачи
Каждую законченную задачу доводить до конца без отдельного вопроса: закоммитить всё, собрать три билда
(Windows, Web, Android; команды в README) и выложить Web + APK на https://maxims.top/prague/
(`scp build/web/* build/android/AlchemistsOfPrague.apk ubuntu@severance.lol:/var/www/maxims/prague/`), затем открыть страницу и проверить.
Затем `git push origin main` и, если изменение заметно игроку, релиз на GitHub: поднять `version/name` и `version/code`
в обоих Android-пресетах (`export_presets.cfg`), пересобрать, `gh release create vX.Y <exe> <apk> --title "Alchemists of Prague X.Y — …"`
с короткими английскими заметками в стиле прошлых релизов (`gh release view v1.3`).

## Скилл пайплайна
Общий для всех игр пайплайн — плагин `game-pipeline` в отдельном репозитории
https://github.com/msveshnikov/claude-game-pipeline (локальный клон `C:\My-progs\claude-game-pipeline`,
он же подключён как `~/.claude/skills/game-pipeline`): концепт, ChatGPT, task1–5, Blender, Godot, выкладка.
Улучшения рабочего процесса, найденные здесь, переносить туда (коммит и push в тот репозиторий), а не только в этот файл.
При релизе плагина поднимать `version` в его `.claude-plugin/plugin.json`.

## Референс-арты через ChatGPT (встроенный браузер)

Референс- и концепт-арты (персонажи, районы, пропсы, настроение сцены) можно заказывать у ChatGPT
во встроенном браузере Claude desktop (инструменты `mcp__Claude_Browser__*`). API и ключи не нужны:
используется обычный аккаунт пользователя, вход в ChatGPT в профиле встроенного браузера уже сохранён.

Порядок работы:
1. Открыть `https://chatgpt.com/` (`preview_start` с `url`). Если страница показывает «Войти»,
   попросить пользователя войти самому, пароль не вводить. На cookie-баннере выбирать «Сохранять только обязательные».
2. Кликнуть в поле «Спросить ChatGPT», ввести промпт, начинающийся с `Generate an image:`, и нажать Enter.
   Генерация занимает 30–90 с: ждать через `computer` → `wait` и проверять скриншотом.
3. Сохранение: навести на картинку, нажать иконку «Поделиться» в правом нижнем углу, затем **«Скачать»**.
   «Скопировать ссылку» не нажимать, она создаёт публичную ссылку.
   Перед скачиванием спрашивать разрешения у пользователя.
4. Встроенный браузер кладёт файл в `%USERPROFILE%\Downloads` под именем `<uuid>.tmp`. Это готовый PNG
   (проверить сигнатуру `89 50 4E 47`). Перенести его в `concept_art/` с осмысленным именем,
   например `prague_old_town_square_dusk.png`. В `concept_art/` лежит `.gdignore`, поэтому Godot эти файлы не импортирует.

Как приложить свою картинку к сообщению (референс, схему уровня), когда кнопки загрузки файла нет:
1. Положить JPEG размером до ~1 МБ в отдельную папку scratchpad и раздать её локальным сервером на `127.0.0.1` с заголовком
   `Access-Control-Allow-Origin: *`. Встроенный браузер localhost открывает.
2. Страница-«прыжок» на localhost делает `fetch` картинки и переходит на
   `https://chatgpt.com/robots.txt#claudefile=<имя>|<data URL>`. Это обязательно robots.txt, а не главная страница:
   если загрузить приложение ChatGPT с огромным якорем в адресе, оно потом не может отправить сообщение (`ERR_CONNECTION_CLOSED`).
3. На robots.txt через `javascript_tool` сохранить строку в `localStorage` и вызвать `history.replaceState`, затем перейти на `https://chatgpt.com/`.
4. Там собрать `File` из base64 через `atob` (`fetch(data:)` блокирует CSP), положить его через `DataTransfer` в
   `input[type=file][accept="image/*"][multiple]`, вызвать `change` и удалить ключ из `localStorage`.
   Перед отправкой дождаться миниатюры в поле ввода, потом ввести текст.

Что не работает (не тратить время):
- `fetch` или `<img>` со страницы ChatGPT на `http://127.0.0.1` блокируются CSP; `window.open` открывает адрес в той же вкладке;
- `navigator.clipboard.write` запрещён (`NotAllowedError`), а `ctrl+v` через `computer` не вставляет картинку из буфера Windows;
- вытаскивать картинку в base64 через `javascript_tool` слишком дорого (около 3 МБ PNG).

### Карта мира (вкладка Map)
`assets/ui/map_prague_painted.png` нарисована ChatGPT по обрезке плана-рендера (`concept_art/map/layout_ref.png`)
и выровнена под него через OpenCV ECC (affine), остаточная ошибка в пределах нескольких пикселей.
Картинка покрывает Godot X/Z-прямоугольник `MAP_PAINTED_RECT` из `blender/scripts/build_prague.py`
(он же `map.rect` в `prague_layout.json`). Если мир меняется: пересобрать план, обрезать, перерисовать, снова выровнять.
Проверка: `godot --path . scenes/game.tscn -- --tour map,x,z,yaw[,y]` сохраняет снимки вкладки Map со стрелкой игрока
в `renders/game/tour_N.png`.

Стиль промптов для этой игры: dark-fantasy action RPG, средневековая Прага около 1400 года, атмосфера в духе Gothic 1–2,
painterly, moody, gritty, факелы, туман, мокрая брусчатка, чешский лев на гербах; `wide cinematic 16:9`
для сцен, `full-body character sheet, front/side/back, neutral background` для персонажей; всегда `no text`.
Пример: `concept_art/prague_old_town_square_dusk.png` (Староместская площадь, рыцарь, лавка алхимика).

## Персонажи из Tripo AI
Вацлав, скелет, рыцарь, алхимик, стражник, голем, восемь горожан и их оружие/предметы — модели Tripo AI (Tripo MCP), поверх процедурного рига
и анимаций через `blender/scripts/tripo_reskin.py` (README, «Rebuilding»; плагин: `references/07-tripo-characters.md`).
`build_characters.py` перезаписывает их процедурными — после него снова прогнать `tripo_reskin.py` для всех них (рост — в README).
Новые анимации добавлять в процедурного персонажа (`build_characters.py`), затем reskin перенесёт их на тело Tripo.

## Google Play
Приложение «Alchemists of Prague», пакет `com.maxsoft.alchemistsofprague`, Play Console app id 4972752803204865798
(dev 5957945224586801272), создано 2026-11-23. Первый выпуск 5 (1.3.1) на 178 стран + страница en-US/ru-RU (8+8 скриншотов,
по 4 на 7"/10" планшеты, баннеры en/ru помечены как ИИ) отправлены на проверку 2026-11-23. Язык по умолчанию en-US; категория «Ролевые»; аудитория 16–17 и 18+;
IARC: PEGI 16, ESRB T; реклама нет, данные не собираются; политика https://maxims.top/prague/privacy.html (`store/privacy.html`).
- AAB: пресет «Android Play» (Gradle, target SDK 36) → `build/play/AlchemistsOfPrague.aab`; поднимать `version/code` в ОБОИХ Android-пресетах.
  Шаблон сборки `android/` (в .gitignore) распакован из export templates 4.7.2.
- Ключ загрузки: `~/.android/alchemistsofprague-upload.jks` (alias `alchemistsofprague`, пароль в `alchemistsofprague-upload.txt`),
  Godot читает его из `.godot/export_credentials.cfg` (preset.3). Никогда не коммитить.
- Графика стора: `-- --storeshots` (окно 1920x1080 через временный override.cfg) → `renders/play/raw/`, затем
  `python tools/play_store.py` → `store/play/` (en/ru скриншоты, баннеры, иконка). Тексты: `store/listing.md`.
  Баннер (арт ChatGPT) помечен в Play как созданный ИИ.
- Загрузка файлов во встроенном браузере: локальный CORS-сервер на 127.0.0.1:8765, JS-клик по «Добавить объекты» нужного слота,
  затем `input[type=file]` ← File из fetch через DataTransfer + событие change. Всплывающие меню и боковые панели Play Console
  не рисуются, пока панель браузера скрыта — тогда попросить пользователя её показать. В узкой панели Play Console
ломает вёрстку: ставить `resize_window` 1366x900 и сбрасывать в конце. Унаследованную графику в переводе
заменяет простая загрузка своих файлов в слот (удалять не нужно).
- Android: рендерер Mobile (Vulkan) с откатом на OpenGL, без MSAA, 80% масштаб рендера при первом запуске.
