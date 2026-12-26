# Сборка релиза

Эти скрипты использовались для сборки `ShortsStudio-Setup-1.3.1.exe`. Толстые
компоненты (`.python313`, модели Whisper, CUDA, залипалки, ffmpeg, yt-dlp) в git
не входят — установщик скачивает их из GitHub Release.

Порядок:

1. Подготовить рабочую копию с `.python313`, `video-tools/models`,
   `video-tools/cuda`, `video-tools/zalipalki/library`, `video-tools/bin`,
   `video-tools/external`, `video-tools/fonts`, `video-tools/source` (демо-исходник).
2. `python packaging/build_payload.py` — собрать очищенный `packaging/payload`
   (без API-ключей, настроек, видео пользователя, результатов и логов).
3. Положить `7zr.exe` в `packaging/tools/` и выполнить
   `python packaging/build_archives.py` — появятся пять архивов в
   `packaging/artifacts` и `payload_manifest.json`.
4. Установить Inno Setup 6.7+ и поправить путь к `ISCC.exe` в
   `packaging/make_online_iss.py`, затем `python packaging/make_online_iss.py`.
5. Опубликовать тег `v1.3.1` и прикрепить к релизу все файлы из
   `packaging/artifacts` (`ShortsStudio-Setup-1.3.1.exe`, пять
   `ShortsStudio-Payload-1.3.1-*.7z`, `SHA256SUMS.txt`).

Онлайн-установщик при запуске скачивает архивы payload из этого же релиза и
проверяет SHA-256. Приложение ищет обновления через
`https://api.github.com/repos/Freresk/shorts-studio/releases/latest`.






