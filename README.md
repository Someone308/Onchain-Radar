# Onchain Radar

Живой радар ликвидности и лаунчпадов. Работает бесплатно на GitHub Actions: каждые 30 минут собирает данные, обновляет дэшборд на GitHub Pages и шлёт сигналы в Telegram.

## Что внутри

| Слой | Источник | Как часто |
|---|---|---|
| Стейблы, TVL, DEX-объём по сетям | DefiLlama (бесплатный API) | раз в ~2 часа |
| Лаунчпады с реальной активностью (по комиссиям) | DefiLlama, категория Launchpad | раз в ~2 часа |
| Площадки по пулам, новые лаунчпады до DefiLlama | GeckoTerminal: Robinhood, Elysium, Ink, Starknet, Solana | каждые 30 минут |
| ETH, USDC, USDT, WBTC, cbBTC в канонических мостах | Ethereum RPC, адреса из Optimism superchain-registry | каждые 30 минут, история копится ежедневно |

Сигналы (`radar/alerts.py`, пороги в `config.json` → `alerts`):
- 💧 приток стейблов в сеть: от $50M за 7 дней или от +15%;
- 🚀 новый лаунчпад: моложе 14 дней и комиссии от $30k в сутки (паттерн Pons V2);
- 📈 разгон лаунчпада на твоих сетях: комиссии от $5k за неделю и +100% неделя к неделе;
- 🔻 затухание: −50% неделя к неделе и меньше 25% от пика (паттерн Montra);
- 🆕 новая площадка на твоей сети с живыми пулами; 🔥 площадка-лаунчпад с 3+ новыми живыми пулами за сутки;
- 🌉 приток ETH в канонический мост от +5% за сутки.

Каждый сигнал повторяется не чаще раза в 24 часа.

## Запуск (10 минут)

1. **Репозиторий.** На github.com нажми New repository, назови `onchain-radar`, сделай **Public** (Pages и Actions для публичного репо бесплатны без лимитов). Загрузи все файлы из архива (Add file → Upload files, перетащи содержимое папки целиком, включая `.github`).
   Если папка `.github` не загрузилась через браузер: Add file → Create new file, имя `.github/workflows/radar.yml`, вставь содержимое файла из архива.
2. **Telegram-бот.**
   - В Telegram открой @BotFather → `/newbot` → получишь токен. Никому его не пересылай, в том числе в чат с Claude.
   - Напиши своему боту любое сообщение.
   - Открой в браузере `https://api.telegram.org/bot<ТОКЕН>/getUpdates` и найди `"chat":{"id":123456789` — это твой chat id.
3. **Секреты.** В репозитории: Settings → Secrets and variables → Actions → New repository secret:
   - `TELEGRAM_BOT_TOKEN` = токен;
   - `TELEGRAM_CHAT_ID` = chat id.
4. **Права на запись.** Settings → Actions → General → Workflow permissions → **Read and write permissions** → Save.
5. **Дэшборд.** Settings → Pages → Source: Deploy from a branch → Branch `main`, папка `/docs` → Save. Адрес будет `https://<твой-логин>.github.io/onchain-radar/`.
6. **Первый запуск.** Вкладка Actions → radar → Run workflow (галочка «Обновить DefiLlama принудительно»). Через 3–6 минут данные появятся на дэшборде, сигналы придут в Telegram.

Первый прогон по GeckoTerminal только запоминает существующие площадки, чтобы не завалить тебя сообщениями. Новые площадки начнут приходить со второго запуска.

## Настройка

- Сети: `config.json` → `targets` и `gecko_networks` (id сетей GeckoTerminal).
- Пороги сигналов: `config.json` → `alerts`.
- Мосты: `config.json` → `bridges.chains`. Сейчас подключены OP Stack сети (Ink, Unichain, OP Mainnet, Soneium, World Chain). Robinhood Chain, Starknet и Elysium устроены иначе: их адреса мостов нужно добавить отдельно.
- Расписание: `.github/workflows/radar.yml` → `cron`. GitHub может задерживать запуск по расписанию на 5–15 минут в часы пик.

## Проверка без сети

`python tests/mock_run.py` прогоняет весь пайплайн на синтетических данных той же формы, что у настоящих API.
