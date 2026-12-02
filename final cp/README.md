# Academic Search Engine using DSA

A DSA-based academic search engine project that collects research-paper data, preprocesses the data, and builds an inverted index for efficient searching.

The project is being developed as a **Data Structures and Algorithms (DSA) capstone project**.

---

## 📌 Current Project Status

The current version of the project implements the initial data pipeline:

```text
OpenAlex API
      ↓
Raw Academic Data
      ↓
Data Extraction
      ↓
Data Quality Check
      ↓
Data Cleaning
      ↓
Inverted Index
```

The search, ranking, graph analysis, and additional DSA components are currently under development.

---

## 🎯 Project Objective

The main objective is to build an academic search engine that demonstrates how different Data Structures and Algorithms can be applied to a real-world search system.

The project will eventually include concepts such as:

- Inverted Index
- Hash Table
- Trie
- Searching
- Sorting
- Priority Queue
- Linked List
- Graph
- BFS
- DFS
- Ranking

---

## 📚 Data Source

The project uses **OpenAlex** as the source of academic research-paper metadata.

The project collects information such as:

- Paper title
- Authors
- Publication year
- Abstract
- Paper ID
- Other available academic metadata

The dataset is generated locally using the data-collection scripts.

### Important

The generated dataset is **not stored in this GitHub repository**.

Each team member can clone the repository and generate the dataset on their own machine.

---

# ⚙️ Setup

## 1. Clone the Repository

```bash
git clone https://github.com/Sahil1221ss/SearchEngine_using_DSA_concept-.git
```

Move into the project directory:

```bash
cd SearchEngine_using_DSA_concept-
```

---

## 2. Create a Python Virtual Environment

```bash
python -m venv .venv
```

---

## 3. Activate the Virtual Environment

### Windows PowerShell

```powershell
.venv\Scripts\activate
```

After activation, the terminal should look similar to:

```text
(.venv) PS C:\...\SearchEngine_using_DSA_concept->
```

---

## 4. Install Required Packages

```bash
pip install -r requirements.txt
```

---

# 📥 Data Collection

The project currently uses OpenAlex to collect academic-paper data.

Run:

```powershell
python src\data_collection\openalex_api.py
```

This collects the raw academic data.

The raw data is stored locally in:

```text
data/raw/
```

---

# 📄 Data Extraction

After collecting the raw data, extract the required paper information:

```powershell
python src\data_collection\data_extractor.py
```

This creates the processed paper dataset:

```text
data/processed/papers.csv
```

The current dataset contains approximately **5,000 academic papers**.

---

# 🔍 Data Quality Check

Before cleaning the dataset, run the quality-check program:

```powershell
python src\preprocessing\data_quality.py
```

This checks information such as:

- Total number of papers
- Missing titles
- Missing abstracts
- Missing authors
- Missing publication years
- Duplicate titles
- Publication-year range
- Abstract availability

---

# 🧹 Data Cleaning

Run:

```powershell
python src\preprocessing\clean_dataset.py
```

This processes the collected dataset and creates:

```text
data/processed/cleaned_papers.csv
```

---

# 🗂️ Building the Inverted Index

The current project uses an **Inverted Index** to organize words and the documents in which they occur.

Conceptually:

```text
machine  → [1, 4, 8, 12]
learning → [1, 3, 8]
network  → [2, 5, 9]
```

This allows the future search system to locate documents containing a particular word without scanning every paper individually.

Run:

```powershell
python src\indexing\inverted_index.py
```

The generated index is stored locally in:

```text
data/index/inverted_index.json
```

To run app :

```Terminal
python -m src.web.app
```

---

# 📁 Project Structure

```text
SearchEngine_using_DSA_concept-/
│
├── data/
│   ├── raw/
│   │   └── .gitkeep
│   ├── processed/
│   │   └── .gitkeep
│   └── index/
│       └── .gitkeep
│
├── docs/
│   ├── project_proposal.pdf
│   ├── system_design.md
│   └── dsa_mapping.md
│
├── src/
│   ├── data_collection/
│   │   ├── openalex_api.py
│   │   └── data_extractor.py
│   │
│   ├── preprocessing/
│   │   ├── data_quality.py
│   │   ├── clean_dataset.py
│   │   ├── text_cleaner.py
│   │   ├── tokenizer.py
│   │   └── stopwords.py
│   │
│   ├── indexing/
│   │   ├── inverted_index.py
│   │   └── index_builder.cpp
│   │
│   ├── search/
│   │   ├── search_engine.py
│   │   └── query_processor.cpp
│   │
│   ├── ranking/
│   │   └── result_ranker.cpp
│   │
│   ├── graph/
│   │   ├── bfs.cpp
│   │   ├── dfs.cpp
│   │   └── citation_graph.cpp
│   │
│   └── dsa/
│       ├── binary_search.cpp
│       ├── graph.cpp
│       ├── hash_table.cpp
│       ├── linked_list.cpp
│       ├── priority_queue.cpp
│       ├── sorting.cpp
│       └── trie.cpp
│
├── tests/
│   ├── test_graph.cpp
│   ├── test_index.cpp
│   ├── test_search.cpp
│   └── test_trie.cpp
│
├── .gitignore
├── README.md
└── requirements.txt
```

---

# 🚫 Dataset and Generated Files

The following files are intentionally **not uploaded to GitHub**:

```text
.venv/
data/raw/*
data/processed/*
data/index/*
```

These files are generated locally by running the project's scripts.

Therefore, after cloning the repository, team members need to run the data-collection and processing steps themselves.

---

# 🧪 Current Pipeline

The current working pipeline is:

```text
1. Collect academic data
        ↓
2. Extract paper information
        ↓
3. Check dataset quality
        ↓
4. Clean dataset
        ↓
5. Build inverted index
```

The current project has successfully generated an academic dataset and an inverted index containing thousands of unique terms.

---

# 🚧 Future Development

The project is currently being expanded into a complete academic search engine.

Planned components include:

```text
Inverted Index
      ↓
Query Processing
      ↓
Search
      ↓
Ranking
      ↓
Priority Queue
      ↓
Trie / Autocomplete
      ↓
Hash Table
      ↓
Citation Graph
      ↓
BFS / DFS
      ↓
Final Search Engine
```

As new features are implemented, this README will be updated with the corresponding setup and execution instructions.

---

## 👥 Team Development

The GitHub repository contains the source code and project documentation.

Team members should:

1. Clone the repository.
2. Create their own Python virtual environment.
3. Install the required packages.
4. Generate the academic dataset locally.
5. Run the preprocessing pipeline.
6. Work on their assigned DSA component.
7. Commit their changes.
8. Push their branch to GitHub.
9. Create a Pull Request for integration.

---

## 📌 Note

This project is under active development. The current README describes the **current implemented pipeline** and will be updated as additional search, ranking, and DSA functionality is integrated.

---

# 🧩 Member B – Query Features and String Algorithms

This section documents the **Member B** query processing and string-algorithm features integrated into the existing Academic Search Engine (`src/search/` and `src/web/`).

## Implemented Features & Algorithms

1. **Boolean Search (`src/search/boolean_search.py`)**
   - **Algorithms / Data Structures**: Lexer + Recursive-Descent AST Parser (`NOT > AND > OR` precedence, parentheses, quoted-phrase isolation) + $O(|A| + |B|)$ Two-Pointer Merging (`intersect_postings` for `AND`, `union_postings` for `OR`, `difference_postings` for `NOT`).
   - **Inverted Index Integration**: Uses the existing sorted document IDs (`doc_idx` ascending) from `data/index/postings.tsv` (with `data/index/inverted_index.json` fallback) and normalizes operands with `src/preprocessing/tokenizer.py`. Matching document IDs are ranked using the existing hybrid BM25 + OpenAlex citation + citation-graph formula (`wCites=0.15`, `wGraph=0.10`).
   - **Validation**: Incomplete or malformed Boolean expressions (e.g., `machine AND`, `AND learning`, `()`, unclosed parentheses/quotes) return a clear validation error without executing misleading queries.

2. **Trie-Based Autocomplete / Prefix Search (`src/search/trie.py`)**
   - **Algorithms / Data Structures**: Character-level `Trie` (`TrieNode` dictionary children) built once at startup from the indexed corpus vocabulary (`data/index/postings.tsv` + canonical surface forms and common hyphenated terms from `data/processed/cleaned_papers.csv`).
   - **Integration**: Cached in memory in `QueryProcessor` and served via `GET /autocomplete?q=<prefix>`. Supports case-insensitive lookup, deduplication, frequency-ordered ranking, and a limit of up to 10 suggestions (default 8).

3. **Levenshtein Edit Distance – Fuzzy Matching (`src/search/fuzzy.py`)**
   - **Algorithms / Data Structures**: Space-optimized Dynamic Programming Levenshtein distance (`levenshtein_distance`) supporting insertion, deletion, and substitution, plus length-difference pruning (`fuzzy_match_dp`).
   - **Integration**: Detects out-of-vocabulary or rare typo tokens and surfaces clickable **"Did you mean: ...?"** suggestions in the web UI without silently rewriting the user's query.

4. **BK-Tree – Typo-Tolerant Vocabulary Lookup (`src/search/fuzzy.py`)**
   - **Algorithms / Data Structures**: Genuine Burkhard-Keller metric tree (`BKTree`, `BKTreeNode`) using Levenshtein edit distance as the metric and triangle-inequality pruning (`[d - max_distance, d + max_distance]`).
   - **Integration**: Cached in memory over the high-confidence indexed vocabulary (`corpus_freq >= 2`) and used by `QueryProcessor.find_similar_words()` and `suggest_spelling()` for fast typo-tolerant lookup.

5. **Exact Phrase Search – KMP (`src/search/phrase_search.py`)**
   - **Algorithms / Data Structures**: Knuth-Morris-Pratt (`compute_lps`, `kmp_search`, `kmp_contains`) linear-time string matching with whole-word boundary verification over normalized abstracts (`data/processed/cleaned_papers.csv`).
   - **Integration**: Quoted phrases (`"..."`) preserve exact word order (including stopwords) and ignore Boolean operator keywords inside quotes. For phrases with non-stopword terms, candidate document indices are prefiltered via two-pointer intersection on the inverted index before running KMP on the actual abstracts; all-stopword phrases scan all cached abstracts directly with KMP.

## How to Run the Updated Application

From the project root (`SearchEngine_using_DSA_concept--member-c-data-evaluation`):

```powershell
..\.venv\Scripts\python.exe -m src.web.app
```

(Or `.venv\Scripts\python.exe -m src.web.app` when running from a root with `.venv` inside it.)

Then open in your browser:

```text
http://127.0.0.1:5000
```

## Example Queries

- **Normal keyword search (C++ BM25 + citation hybrid)**: `machine learning`
- **Boolean AND / OR / NOT & parentheses**:
  - `machine AND learning`
  - `machine OR learning`
  - `machine NOT learning`
  - `machine AND learning OR artificial intelligence`
  - `(machine OR deep) AND learning`
- **Autocomplete endpoint**: `GET http://127.0.0.1:5000/autocomplete?q=mach`
- **Fuzzy spelling suggestions**: `serch algorithms`, `machne learning`, `artifical intelligence`, `lerning`
- **Exact phrase search (KMP)**: `"machine learning algorithms"`
- **Combined Boolean + Phrase**: `"machine learning algorithms" NOT healthcare`

## How to Test Member B Features

Run all Member B unit and real-dataset integration tests:

```powershell
..\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_member_b_*.py" -v
```

Run existing C++ tests (with 64-bit UCRT64 runtime on `PATH`):

```powershell
$env:PATH = "C:\msys64\ucrt64\bin;$env:PATH"
.\build\test_dijkstra.exe
.\build\test_heap.exe
.\build\test_citation_graph.exe data\processed\cleaned_papers.csv
.\build\test_citation_connectivity.exe data\processed\cleaned_papers.csv
```

## Known Limitations

- Ordinary lowercase words `"and"`, `"or"`, and `"not"` are treated as natural-language stopwords (not Boolean operators) to preserve normal keyword search compatibility; Boolean operators must be uppercase (`AND`, `OR`, `NOT`).
- Purely negative unary queries (e.g., `NOT learning`) or all-stopword phrases have no positive BM25 query terms, so matching papers are ordered by their hybrid citation + graph importance score.
- The existing `tests/test_search.cpp` and `tests/test_hybrid.cpp` golden-BM25 comparison targets `tests/golden_bm25.tsv`, which reflects an earlier dataset snapshot before the 10,000-paper index was generated.
