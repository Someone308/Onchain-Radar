# Onchain Radar

Живой радар ликвидности, лаунчпадов и камбэк-токенов для Robinhood Chain, Ink, Elysium, Starknet и Solana. Работает бесплатно на GitHub Actions: сборщик запускается по расписанию, кладёт данные в `docs/data/latest.json`, дашборд на GitHub Pages читает их и обновляется сам. Сигналы в Telegram по желанию.

## Что внутри

| Вкладка | Источник | Как часто |
|---|---|---|
| Обзор, оценка сети 0–100 | всё ниже | каждый запуск |
| Лидеры роста (токены) | GeckoTerminal: пулы + дневные свечи | каждый запуск |
| Камбэк-лист: токены с ATH капой от $500k | CoinGecko (ATH, категории лаунчпадов) + GeckoTerminal (возраст, ликвидность, покупатели, холдеры) | поиск новых раз в 6 часов, цены каждый запуск |
| Сети: стейблы, TVL, DEX-объём | DefiLlama | раз в ~2 часа |
| Лаунчпады по комиссиям | DefiLlama, категория Launchpad | раз в ~2 часа |
| Площадки и новые пулы | GeckoTerminal | каждый запуск |
| Мосты (все, по активам) | ETHBEAT API (бывший L2BEAT) + Ethereum RPC для канонических мостов | каждый запуск |
| Сигналы | `radar/alerts.py` | каждый запуск |
| Кейсы | зашиты в страницу | вручную |

Правила камбэк-листа (`config.json` → `comeback`):
- ATH капа от `min_ath_mc` ($500k);
- Solana и Robinhood: только токены моложе `max_age_days` (90 дней), остальные сети любой возраст;
- `seeds`: токены, которых нет на CoinGecko (найдены на Defined), сборщик ведёт их через GeckoTerminal и считает ATH по дневным свечам;
- «Живость» 0–100: оборот к капе, покупатели за 24ч, ликвидность, рост 7д, прирост холдеров за 7 дней (история холдеров копится в `data/state.json`).

## Структура

```
.github/workflows/radar.yml   расписание и запуск
config.json                   сети, пороги, камбэк-лист, мосты
radar/collect.py              сборщик (только стандартная библиотека Python)
radar/comeback.py             камбэк-лист
radar/alerts.py               сигналы и Telegram
docs/template.html            исходник страницы
docs/cases.js                 кейсы, вставляются в шаблон вместо /*CASES*/
docs/index.html               готовая страница для GitHub Pages
docs/data/latest.json         данные для страницы (пишет сборщик)
data/state.json               история и память между запусками (пишет сборщик)
tests/mock_run.py             прогон всего пайплайна на синтетических данных
tests/mock_comeback.py        тест камбэк-листа
```

## Запуск с нуля (10–15 минут)

1. **Репозиторий.** github.com → New repository → имя `Onchain-Radar` → **Public** (для публичного репо Actions и Pages бесплатны) → Create.
2. **Загрузи файлы.** Add file → Upload files → перетащи **содержимое** папки `onchain-radar` (не саму папку). Папка `.github` в браузере часто не загружается: тогда Add file → Create new file, в поле имени набери `.github/workflows/radar.yml` и вставь текст файла. Commit changes.
3. **Права на запись.** Settings → Actions → General → Workflow permissions → **Read and write permissions** → Save. Без этого сборщик не сможет сохранить данные.
4. **Дашборд.** Settings → Pages → Source: Deploy from a branch → Branch `main`, папка `/docs` → Save. Через минуту страница будет на `https://<логин>.github.io/Onchain-Radar/`.
5. **Первый запуск.** Вкладка Actions → если просит, нажми «I understand my workflows, go ahead and enable them» → слева `radar` → Run workflow → поставь галочку «Обновить DefiLlama принудительно» → Run. Первый прогон идёт 10–20 минут (CoinGecko и GeckoTerminal медленные на бесплатных лимитах).
6. **Проверь.** Зелёная галочка в Actions и новый коммит `data ...` в репозитории. Обнови страницу дашборда: вверху время «Обновлено», вкладка «Камбэк-лист» заполнена.
7. **Telegram (по желанию).** @BotFather → `/newbot` → токен. Напиши боту любое сообщение, открой `https://api.telegram.org/bot<ТОКЕН>/getUpdates`, найди `"chat":{"id":...}`. Settings → Secrets and variables → Actions → New repository secret: `TELEGRAM_BOT_TOKEN` и `TELEGRAM_CHAT_ID`. Токен никому не пересылай.

## Обновление уже работающего репозитория

Замени файлы на новые (Add file → Upload files в нужной папке, или открой файл → карандаш → вставь новый текст → Commit). Обязательно вместе: `radar/collect.py`, `radar/comeback.py`, `radar/alerts.py`, `config.json`, `docs/index.html`, `docs/template.html`, `.github/workflows/radar.yml`. Файлы `docs/data/latest.json` и `data/state.json` не трогай: в них история.

## Расписание

`cron: "7,37 * * * *"` = каждые 30 минут. На практике GitHub запускает малоактивные репозитории раз в 1–6 часов, это нормально. Запустить вручную: Actions → radar → Run workflow.

## Настройка

- Сети: `config.json` → `targets`, `gecko_networks` (id сетей GeckoTerminal).
- Пороги сигналов: `config.json` → `alerts`.
- Камбэк-лист: `config.json` → `comeback` (категории CoinGecko по сетям, возраст, порог ATH, `seeds`).
- Мосты: `config.json` → `bridges` (канонические OP Stack) и `ethbeat.projects`.
- Кейсы: правь `docs/cases.js` и пересобери страницу:
  `python -c "open('docs/index.html','w').write(open('docs/template.html').read().replace('/*CASES*/',open('docs/cases.js').read()))"`

## Если что-то не работает

- **Красный крестик в Actions:** открой запуск → шаг «Collect + alerts» → последние строки лога. Сборщик не падает из-за одного источника: слой с ошибкой берётся из прошлого запуска.
- **`Permission denied` / `403` при push:** не включён пункт 3.
- **Страница пустая или 404:** не включён пункт 4, или ещё не прошёл первый запуск.
- **Камбэк-лист пустой:** CoinGecko иногда режет запросы с серверов GitHub. Следующий запуск подтянет; ручной запуск с галочкой форсирует поиск.
- **Долгий запуск:** у джоба лимит 90 минут, у шага сбора 70 минут. Камбэк-лист сам останавливается через 50 минут от старта (`RADAR_BUDGET_MIN` в `radar.yml`) и досчитывает остальное в следующем запуске. Основные данные сохраняются до камбэк-листа, поэтому даже прерванный запуск их коммитит.

## Проверка без сети

```
python tests/mock_run.py
python tests/mock_comeback.py
```

## Вкладка «Сегодня» и быстрый контур (v3)

- `radar/fast.py` запускается workflow `fast.yml` каждые 20 минут (GitHub может реже). Пишет `docs/data/fast.json` и `data/fast_state.json`, с основным сборщиком не конфликтует.
- **Умные кошельки** (`radar/smart.py`): список в `data/wallets.txt` (196 проверенных трейдеров, C = ядро, G = хороший). Покупки за 48 часов берутся из открытого API Blockscout для Ink и Robinhood. Покупка = токен пришёл на кошелёк в транзакции, которую кошелёк отправил сам (эйрдропы и переводы не считаются). Elysium пока без открытого API обозревателя.
- **Идеи** (`radar/ideas.py`): очки за каждый слой (умные кошельки, импульс цены, камбэк, горячая сеть), бонус за совпадение, штраф за позднюю стадию и риски. На главную попадают 3–5 лучших. Пороги в `config.json` → `ideas`.
- **Журнал сигналов** (`radar/track.py`): каждая идея с оценкой от 45 и каждый сигнал токена записываются с ценой, через 1 ч, 24 ч и 7 дней фиксируется результат. Таблица «Точность сигналов».
- **Telegram:** если заданы секреты, приходят только идеи с оценкой от 70, не больше 3 в день.
- Чтобы добавить кошельки, допиши строки в `data/wallets.txt` в том же формате.
- **Ключ Blockscout (нужен для умных кошельков):** обозреватели Blockscout отклоняют запросы с серверов GitHub без ключа. Ключ бесплатный: зарегистрируйся на dev.blockscout.com, создай API key, затем в репозитории Settings → Secrets and variables → Actions → New repository secret, имя `BLOCKSCOUT_API_KEY`, значение ключ. Ключ в чат и в код не вставляй. Без ключа блок «Умные кошельки» покажет, что данные не получены, остальные идеи работают.
- Тест: `python tests/mock_fast.py`.
