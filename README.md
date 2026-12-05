<p align="center">
  <img src="tools/desktop-flasher/ommesh.png" width="72" alt="">
</p>

<h1 align="center">MeshCore OTA</h1>
<p align="center">Загрузка, обновление и восстановление прошивок нод MeshCore.</p>

<p align="center">
  <a href="https://github.com/AVA55LV/meshcore-rs/releases/tag/ota-app-v1.4.0"><strong>Скачать актуальную версию</strong></a>
  · Android · Windows · macOS · Linux
</p>

**MeshCore OTA** объединяет выбор прошивки, подключение к ноде и запись в одном приложении. Если в месте установки нет интернета, скачайте прошивку заранее и откройте её в разделе «Офлайн».

| Подключение | Что можно сделать |
| --- | --- |
| **USB** | Проверить плату, открыть текстовую консоль, обновить прошивку или восстановить устройство. Для поддерживаемых загрузчиков nRF доступен UF2. |
| **Wi-Fi** | Подключиться к компаньону по TCP или выбрать веб-обновление репитера. Для веб-обновления нужны адрес страницы, одноразовый код и подходящий образ. |
| **Bluetooth** | Найти поддерживаемую ноду или загрузчик и обновить прошивку без кабеля. Доступность зависит от платы, загрузчика и драйвера. |

В каталоге GitHub можно выбрать источник, модель, роль и тип выпуска. Скачивание не запускает прошивку. Дельта подходит только для той версии, для которой она собрана.

**Резервная копия ESP по USB.** Сохраните полную копию `.mcobak` в «Загрузки → ota-app → Backups». На совместимой плате можно отдельно перенести ключ и настройки, оставив текущую прошивку, или восстановить всю память. Очистка перед обычной прошивкой включается отдельно и требует подтверждения. Подробные шаги и ограничения: [Справка по резервному копированию и восстановлению](docs/esp-backup.md).


## Скриншоты

Интерфейс готовящейся **MeshCore OTA 1.5.0** на четырёх платформах. Основное действие выделено синей заливкой, дополнительные кнопки обведены, недоступные приглушены. В примерах каталога показаны демонстрационные файлы.

### Android

<table>
  <tr><th>Подключение по USB</th><th>Обновление по Wi-Fi</th></tr>
  <tr>
    <td align="center"><img src="docs/screenshots/android-usb.png" width="235" alt="MeshCore OTA для Android, экран USB"></td>
    <td align="center"><img src="docs/screenshots/android-wifi.png" width="235" alt="MeshCore OTA для Android, экран Wi-Fi"></td>
  </tr>
</table>

### Windows

<table>
  <tr><th>Главное окно</th><th>Wi-Fi: обновление репитера</th></tr>
  <tr>
    <td><img src="docs/screenshots/windows-usb.png" width="450" alt="MeshCore OTA для Windows, главное окно"></td>
    <td><img src="docs/screenshots/windows-wifi-repeater.png" width="450" alt="MeshCore OTA для Windows, экран веб-обновления репитера"></td>
  </tr>
</table>

### macOS

<table>
  <tr><th>Главное окно</th><th>Каталог прошивок из GitHub</th></tr>
  <tr>
    <td><img src="docs/screenshots/macos-usb.png" width="450" alt="MeshCore OTA для macOS, главное окно"></td>
    <td><img src="docs/screenshots/macos-catalog-demo.png" width="450" alt="MeshCore OTA для macOS, каталог прошивок"></td>
  </tr>
</table>

### Linux

<table>
  <tr><th>Главное окно</th><th>Каталог прошивок из GitHub</th></tr>
  <tr>
    <td><img src="docs/screenshots/linux-usb.png" width="450" alt="MeshCore OTA для Linux, главное окно"></td>
    <td><img src="docs/screenshots/linux-catalog-demo.png" width="450" alt="MeshCore OTA для Linux, каталог прошивок"></td>
  </tr>
</table>

> [!IMPORTANT]
> Перед прошивкой сверьте точную модель и роль ноды и сохраните важные настройки. Не отключайте питание или кабель во время записи. Все действия выполняются на свой страх и риск.

---

[Исходный проект MeshCore RS](https://github.com/cm4ker/meshcore-rs)
