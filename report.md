# Звіт з практичного заняття «Нейросимвольний розв'язувач логічних задач»

- **Виконавець:** `Кулик К. Р.`
- **Академічна група:** `ІПЗм-26-2`
- **Набір задач:** **D**
- **Модель:** `qwen2.5:3b` (локально через Ollama)

---

## 1. Мета та постановка завдання

Метою практичного заняття є емпіричне порівняння двох підходів до розв'язання логічних задач:

1. **Монолітного конвеєра** (`src/monolith.py`), у якому велика мовна модель (LLM) `qwen2.5:3b` читає текст задачі та одразу повертає міркування і фінальну відповідь у форматі JSON.
2. **Гібридного (нейросимвольного) конвеєра** (`src/hybrid.py`), у якому LLM виступає формалізатором — перекладає текст задачі у проміжне представлення (IR), після чого IR валідується та передається детермінованому SMT-розв'язувачу **Z3** (`src/ir_solver.py`).

Завдання полягає не в тому, щоб «довести» перевагу одного з підходів, а в тому, щоб з'ясувати, де саме відмовляє кожен із них, класифікувати помилки та визначити інженерні засоби, які зменшують частоту таких відмов.

Для виконання обрано набір задач **D** (`problems/team-D.md`), що містить п'ять обов'язкових задач:

- **D1** — *Knights and knaves (5)* (лицарі та негідники, 5 осіб);
- **D2** — *Four houses* (задача типу «зебра», 4 будинки × 3 атрибути);
- **D3** — *Parking lot* (задача типу «зебра», 5 місць × 5 атрибутів);
- **D4** — *Bookshelf* (впорядкування 4 книг на полиці);
- **D5** — *Class photo* (впорядкування 6 учнів у шеренгу).

Усі п'ять задач мають статус `unique` (єдиний розв'язок).

---

## 2. Опис реалізації

### 2.1 Монолітний конвеєр

Монолітний конвеєр `src/monolith.py` використовувався **без змін** як базовий орієнтир для порівняння. Він формує один запит до моделі `qwen2.5:3b` із вимогою спочатку викласти покрокові міркування у полі `reasoning`, а потім визначити `status` і заповнити `solution`.

### 2.2 Гібридний конвеєр (`src/hybrid.py`)

Основні зміни внесено до файлу `src/hybrid.py`:

1. **Промпт формалізатора (`FORMALIZER_PROMPT`).**  
   Промпт розширено загальними правилами кодування (без прив'язки до конкретних задач набору D):
   - обмеження на імена змінних (лише коректні ідентифікатори Python);
   - шаблони для задач впорядкування (`all_different`, «на краю», «одразу праворуч/ліворуч», «поруч», «між»);
   - шаблони для задач типу «зебра» (одна змінна на кожне значення атрибута з доменом `[1, N]`, окрема група `all_different` для кожної категорії);
   - шаблони для задач про лицарів і негідників (змінні `[0, 1]`, твердження особи `X` як `X == (S)`);
   - один загальний приклад (few-shot) на основі демонстраційної задачі про три потяги (`Regional`, `Intercity`, `Express`).

2. **Валідація IR (`validate_ir`).**  
   Функція перевіряє:
   - наявність і непорожність словника `variables`;
   - коректність імен змінних (`isidentifier()`) та доменів (`[lo, hi]` з `lo <= hi` або `{"values": [int, ...]}`);
   - існування всіх змінних, згаданих у `all_different`;
   - синтаксичну коректність обмежень та `objective` шляхом виклику `ir_solver.build(ir)` (та розбору виразу цільової функції через `ast.parse`) з перехопленням винятків `ValueError`, `SyntaxError`, `KeyError`, `TypeError` і поверненням зрозумілих повідомлень про помилки.

3. **Одна повторна спроба у `solve()`.**  
   Якщо `validate_ir(ir)` повертає список помилок, конвеєр виконує рівно одну повторну спробу формалізації, передаючи текст помилок у параметрі `feedback`, повторно валідує результат і фіксує обидві спроби у `trace["attempts"]`. Якщо помилки залишаються, піднімається `HybridError`.

4. **Визначення статусу розв'язку (`run_solver`).**  
   Замість базового `limit=1` використано `ir_solver.solve(ir, limit=2)`. Двох розв'язків достатньо, щоб детерміновано розрізнити всі три статуси без оптимізації: `0` → `none`, `1` → `unique`, `≥ 2` → `multiple`.

5. **Оформлення відповіді (`present`).**  
   Залишено базову реалізацію, у якій статус та значення `objective` беруться виключно з результату Z3, а відображення значень змінних у потрібний формат відповіді виконує модель (якщо статус не `none`).

---

## 3. Результати експерименту

Підсумковий прогін виконано командою `python src/run.py --team D` (20 запусків: 5 задач × 2 конвеєри × 2 запуски). Оцінювання виконано скриптом `evaluate.py --team D`.

### 3.1 Зведена таблиця «5 задач × 2 конвеєри»

| Задача | Назва | Моноліт (правильних) | Коди помилок (моноліт) | Гібрид (правильних) | Коди помилок (гібрид) |
|---|---|---|---|---|---|
| D1 | Knights and knaves (5) | 0/2 | `M-S` (run 1), `M-S` (run 2) | 0/2 | `H-F` (run 1), `H-F` (run 2) |
| D2 | Four houses | 0/2 | `M-R` (run 1, ліміт токенів), `M-R` (run 2) | 0/2 | `H-V` (run 1, ліміт токенів), `H-V` (run 2, ліміт токенів) |
| D3 | Parking lot | 0/2 | `M-R` (run 1, ліміт токенів), `M-S` (run 2) | 0/2 | `H-V` (run 1, ліміт токенів), `H-V` (run 2, ліміт токенів) |
| D4 | Bookshelf | 0/2 | `M-S` (run 1), `M-R` (run 2) | 0/2 | `H-F` (run 1), `H-F` (run 2) |
| D5 | Class photo | 0/2 | `M-R` (run 1), `M-R` (run 2) | 0/2 | `H-F` (run 1), `H-F` (run 2) |
| **Разом** | **5 задач** | **0/10** | — | **0/10** | — |

### 3.2 Середній час та кількість звернень до моделі

| Конвеєр | Загальний час (10 запусків) | Середній час на запуск | Середня кількість звернень до LLM |
|---|---|---|---|
| Моноліт (`src/monolith.py`) | 181,5 с | 18,15 с | 1,0 |
| Гібрид (`src/hybrid.py`) | 323,6 с | 32,36 с | 1,0 |

---

## 4. Аналіз відмов

### 4.1 Класифікація усіх невдалих запусків

| Задача | Конвеєр | Запуск | Статус / очікуваний | Код | Коротке обґрунтування |
|---|---|---|---|---|---|
| D1 | monolith | 1 | `multiple` / `unique` | `M-S` | Хибний статус (збіг 40% значень) |
| D1 | monolith | 2 | `multiple` / `unique` | `M-S` | Хибний статус (збіг 40% значень) |
| D1 | hybrid | 1 | `none` / `unique` | `H-F` | Валідний IR, але додано `all_different` на 5 бінарних змінних `[0, 1]` і зайві обмеження |
| D1 | hybrid | 2 | `none` / `unique` | `H-F` | Помилка формалізації обмежень задачі лицарів і негідників |
| D2 | monolith | 1 | ERROR (2048 токенів) | `M-R` | Зациклення/вичерпання ліміту під час міркування (41,3 с) |
| D2 | monolith | 2 | `unique` / `unique` | `M-R` | Порушено умови задачі (збіг 42% значень) |
| D2 | hybrid | 1 | ERROR (2048 токенів) | `H-V` | Модель не завершила генерацію IR у межах 2048 токенів (49,0 с) |
| D2 | hybrid | 2 | ERROR (2048 токенів) | `H-V` | Модель не завершила генерацію IR у межах 2048 токенів (60,0 с) |
| D3 | monolith | 1 | ERROR (2048 токенів) | `M-R` | Вичерпання ліміту токенів на великій задачі (71,8 с) |
| D3 | monolith | 2 | `multiple` / `unique` | `M-S` | Хибний статус (збіг 0% значень) |
| D3 | hybrid | 1 | ERROR (2048 токенів) | `H-V` | Модель не завершила генерацію IR у межах 2048 токенів (70,4 с) |
| D3 | hybrid | 2 | ERROR (2048 токенів) | `H-V` | Модель не завершила генерацію IR у межах 2048 токенів (68,1 с) |
| D4 | monolith | 1 | `multiple` / `unique` | `M-S` | Хибний статус (збіг 50% значень) |
| D4 | monolith | 2 | `unique` / `unique` | `M-R` | У міркуванні переплутано напрямок «праворуч» (`Dictionary=3, Novel=2`) |
| D4 | hybrid | 1 | `none` / `unique` | `H-F` | Замість `Novel == Dictionary + 1` записано `Dictionary == Atlas - 1` і `Novel == Atlas + 1` |
| D4 | hybrid | 2 | `none` / `unique` | `H-F` | Помилка формалізації просторових обмежень |
| D5 | monolith | 1 | `unique` / `unique` | `M-R` | Порушено умови порядку (збіг 67% значень) |
| D5 | monolith | 2 | `unique` / `unique` | `M-R` | Порушено умови порядку (збіг 33% значень) |
| D5 | hybrid | 1 | `none` / `unique` | `H-F` | Некоректна формалізація обмежень на відстань між учнями |
| D5 | hybrid | 2 | `none` / `unique` | `H-F` | Некоректна формалізація обмежень на відстань між учнями |

### 4.2 Детальний розбір двох найпоказовіших відмов

#### Приклад 1: Монолітний конвеєр — `D4`, запуск 2 (`M-R`)

Умова 2 задачі **D4** (*Bookshelf*): *"The novel stands immediately to the right of the dictionary."*

Фрагмент `trace.reasoning` із файлу `results/D/D4__monolith__run2.json`:

```text
If the atlas is at position 1, the novel must be at position 2. The dictionary
and cookbook must be at positions 3 and 4. Since the cookbook cannot be next to
the atlas, the only possible positions for the cookbook and dictionary are 3 and 4.
But since the novel is to the right of the dictionary, the dictionary must be at
position 3 and the cookbook at position 4. This satisfies all conditions.
```

Отримана відповідь: `{"Dictionary": 3, "Atlas": 1, "Novel": 2, "Cookbook": 4}`.  
**Причина відмови:** модель зробила локально суперечливий висновок — маючи `Novel = 2` і `Dictionary = 3`, вона стверджує, що `Novel` стоїть праворуч від `Dictionary` і що «це задовольняє всі умови». Без символьної перевірки модель не здатна надійно відстежити просту числову нерівність `Novel == Dictionary + 1`.

#### Приклад 2: Гібридний конвеєр — `D1`, запуск 1 (`H-F`)

У задачі **D1** (*Knights and knaves*) 5 осіб можуть бути або лицарем (`1`), або негідником (`0`).

Фрагмент `trace.attempts[0].ir` із файлу `results/D/D1__hybrid__run1.json`:

```json
{
  "variables": {
    "Alla": [0, 1], "Bohdan": [0, 1], "Vitalii": [0, 1],
    "Hanna": [0, 1], "Dariia": [0, 1]
  },
  "all_different": [["Alla", "Bohdan", "Vitalii", "Hanna", "Dariia"]],
  "constraints": [
    "Alla == (Bohdan == 1) and (Vitalii == 1)",
    "Bohdan == (Hanna == 0)",
    "Vitalii == (Alla == 1) or (Dariia == 1)",
    "Hanna == ((Alla == 1) + (Bohdan == 1) + (Vitalii == 1) + (Hanna == 1) + (Dariia == 1) == 2)",
    "Dariia != (Vitalii == 1)",
    "Dariia != (Alla == 1)",
    "Alla + Bohdan + Vitalii + Hanna + Dariia == 3"
  ]
}
```

**Причина відмови:** синтаксично IR валідний (`errors: []`), тому валідатор не відхилив його, а Z3 абсолютно точно довів, що система несумісна (`status: "none"`). Тут накопичилися одразу кілька помилок формалізації:
1. Усі 5 бінарних змінних з доменом `[0, 1]` поміщено в `all_different` — це гарантує суперечність за принципом Діріхле (неможливо призначити 5 різних значень із множини `{0, 1}`).
2. У першому й третьому обмеженнях бракує зовнішніх дужок навколо `and` / `or`.
3. Додано вигадані умови `"Dariia != (Alla == 1)"` та `"Alla + Bohdan + Vitalii + Hanna + Dariia == 3"`, яких немає в тексті задачі.

---

## 5. Висновки

1. **Коли доцільний кожен підхід.**  
   Для задач із жорсткими комбінаторними та просторовими обмеженнями, де потрібна гарантія правильності й єдиності розв'язку (`unique` / `multiple` / `none`), **гібридний підхід** концептуально надійніший, адже Z3 повністю усуває арифметичні та перебірні помилки й гарантує коректний статус. Водночас експеримент підтвердив головну тезу курсу: *помилки не зникають, а переміщуються* — у малій моделі `qwen2.5:3b` слабким місцем стає сама формалізація (`H-F`) та генерація довгих JSON-структур (`H-V`).

2. **Яка одна зміна найбільше покращила гібридний конвеєр.**  
   Перехід у `run_solver` на `limit=2` та додавання суворої структурної валідації `validate_ir()` із викликом `ir_solver.build(ir)` і механізмом повторної спроби. Це дозволило повністю виключити помилки виду `H-I` (хибна інтерпретація статусу розв'язувача) та чітко локалізувати помилки на етапі формалізації.

3. **Що варто змінити далі.**  
   - Додати в `validate_ir()` семантичну перевірку принципу Діріхле для `all_different` (кількість змінних у групі не повинна перевищувати розмір об'єднання їхніх доменів — це одразу зловило б помилку `D1 hybrid`).
   - Розширити промпт окремим прикладом (few-shot) для задач *Knights and knaves* та *Zebra*, щоб модель не дублювала зайві обмеження.
   - Для зменшення випадків `H-V` на великих задачах (D2, D3) використовувати коротший, більш структурований формат запиту або потужнішу модель для етапу формалізації.

---

## 6. Посилання на репозиторій

- **Репозиторій GitHub:** https://github.com/NureKucheriavenkoKristina/practical-task
- **Теґ із результатами запусків:** `practical-runs`

---

## 7. Декларація щодо використання інструментів штучного інтелекту

Для виконання практичної роботи використано:
- локальну велику мовну модель **`qwen2.5:3b`** (через Ollama) — як досліджуваний компонент обох конвеєрів (`src/monolith.py` та `src/hybrid.py`) відповідно до вимог завдання;
- ШІ-асистент (Antigravity) — для допомоги з реалізацією `src/hybrid.py`, запуском скриптів та структуруванням тексту звіту.

Усі результати прогонів (`results/D/*.json`) отримано автоматично без ручного редагування.

---

## 8. Перелік використаних джерел

1. Методичні вказівки до самостійного виконання практичного заняття «Нейросимвольний розв'язувач логічних задач».
2. Документація формату IR (`docs/ir.md`) стартового репозиторію `https://github.com/ddashenkov/hybrid-practice`.
3. de Moura, L., & Bjørner, N. (2008). *Z3: An Efficient SMT Solver*. Tools and Algorithms for the Construction and Analysis of Systems (TACAS).
4. Kautz, H. (2022). *The Third AI Summer: AAAI Robert S. Engelmore Memorial Lecture*. AI Magazine.

---

## Додаток А. Повний текст промптів

### А.1 `IR_SPEC` (`src/hybrid.py`)

```text
IR format (JSON):
{
  "variables": {"<name>": [lo, hi]  or  {"values": [v1, v2, ...]}},     integer variables and their domains
  "all_different": [["<name>", ...], ...],                                 groups whose values must all differ
  "constraints": ["<expression>", ...],                                    every expression must be true
  "objective": {"maximize": "<expression>"}  or  {"minimize": "<expression>"}   ONLY for optimisation problems
}
Expressions may use: integer numbers, variable names, + - * // %, == != < <= > >=, and, or, not, abs(), parentheses.
Inside arithmetic a comparison counts as 1 (true) or 0 (false), e.g. "(A == 1) + (B == 1) == 1".
Variable names must be identifiers: letters, digits and underscores only, no spaces.
```

### А.2 `FORMALIZER_PROMPT` (`src/hybrid.py`)

```text
Translate the logic puzzle below into the IR JSON format. Do NOT solve the puzzle; only encode the variables, domains, all_different groups, and constraints.

{ir_spec}

General encoding guidelines:
1. Variable names must be simple identifiers (letters, digits, underscores only; no spaces or hyphens).
2. For ordering / line-up / bookshelf / photo problems (positions 1 to N from left to right):
   - Create one variable per entity with domain [1, N].
   - Add all entity variables to a single "all_different" group.
   - "at one of the two ends": (X == 1) or (X == N).
   - "at the left end": X == 1; "at the right end": X == N; "second from the left": X == 2.
   - "immediately to the right of": A == B + 1; "immediately to the left of": A == B - 1.
   - "next to": abs(A - B) == 1.
   - "somewhere to the left of": A < B; "somewhere to the right of": A > B.
   - "exactly K people/items stand between A and B": abs(A - B) == K + 1.
3. For zebra / grid puzzles (N houses/spots with multiple attribute categories):
   - Create one variable per attribute value with domain [1, N], representing the house/spot number (1..N) that has that value.
   - Add each category's variables as a separate list inside "all_different".
   - If two attributes belong to the same house/spot, write: Attr1 == Attr2.
   - Use the same spatial constraints (==, <, >, abs(A - B) == 1, etc.) on those variables.
4. For knights and knaves puzzles:
   - Create one variable per person with domain [0, 1], where 1 means knight (always tells the truth) and 0 means knave (always lies).
   - Each statement S made by person X becomes the constraint: X == (S).
   - "A and B are both knights": (A == 1) and (B == 1).
   - "A is a knave": A == 0.
   - "A or B is a knight": (A == 1) or (B == 1).
   - "A and B are of different kinds": A != B.
   - "Exactly K of us are knights": (P1 == 1) + (P2 == 1) + ... == K.
5. For optimisation problems:
   - Use binary [0, 1] or integer domains as needed and include "objective": {"maximize": "..."} or {"minimize": "..."}.
6. Do not invent unsupported functions (only abs() is allowed). Always use == for equality, never =.
7. Include every single clue from the puzzle as a constraint.

Worked example (ordering puzzle):
Puzzle: Three trains leave from platforms 1, 2 and 3: an intercity, a regional and an express, one per platform. The express does not leave from platform 1. The regional leaves from a platform with a lower number than the intercity. The intercity does not leave from platform 3.
IR:
{
  "variables": {"Intercity": [1, 3], "Regional": [1, 3], "Express": [1, 3]},
  "all_different": [["Intercity", "Regional", "Express"]],
  "constraints": ["Express != 1", "Regional < Intercity", "Intercity != 3"]
}

Puzzle:
{text}
{feedback}
```
