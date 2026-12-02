# 2D15P multimeter panel / Панель мультиметра 2D15P

**EN.** Live readings from the FNIRSI 2D15P multimeter, with a needle gauge, MIN/MAX/AVG, a trend chart and
CSV recording. Needs the mod with module `dmm-stream` on the device.

1. Connect the device with a USB cable (USB Sharing off) and open the multimeter page.
2. Open `index.html` in Edge or Chrome (double-click is enough; nothing to install).
3. Press **Connect** and choose the 2D15P port. **Record** writes every reading to a CSV file.

The page only listens. The only thing it sends is `*IDN?`, to recognise the device.

**UK.** Живі показання мультиметра FNIRSI 2D15P: стрілка, MIN/MAX/AVG, графік тренду й запис у CSV.
Потрібен мод з модулем `dmm-stream` на приладі.

1. Під'єднайте прилад USB-кабелем (USB Sharing вимкнено) і відкрийте сторінку мультиметра.
2. Відкрийте `index.html` в Edge або Chrome (досить подвійного клацання; нічого не встановлювати).
3. Натисніть **Підключити** і виберіть порт 2D15P. **Запис** пише кожне показання у файл CSV.

Сторінка лише слухає прилад. Надсилає тільки `*IDN?`, щоб його впізнати.

Tests / тести: `node --test tools/host/dmm-panel/dmm-core.test.js`.
