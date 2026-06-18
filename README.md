<p align="center">
  <img src="frontend/logo.png" alt="TruthLens AI Logo" width="160" />
</p>

<h1 align="center">🔬 TruthLens AI — Autonomous Misinformation Detection Platform</h1>

<p align="center">
  <em>An AGI-Inspired, Multi-Agent Deep Research System for Real-Time Fake News Detection</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" />
  <img src="https://img.shields.io/badge/Gemini_AI-8E75B2?style=for-the-badge&logo=googlegemini&logoColor=white" />
  <img src="https://img.shields.io/badge/ChromaDB-FF6F00?style=for-the-badge&logo=databricks&logoColor=white" />
  <img src="https://img.shields.io/badge/Playwright-2EAD33?style=for-the-badge&logo=playwright&logoColor=white" />
  <img src="https://img.shields.io/badge/License-MIT-green?style=for-the-badge" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Deep_Research-v5.0-blueviolet?style=flat-square" />
  <img src="https://img.shields.io/badge/Agents-7_Autonomous-orange?style=flat-square" />
  <img src="https://img.shields.io/badge/Pipeline-9_Stage-blue?style=flat-square" />
  <img src="https://img.shields.io/badge/Iterations-Up_to_3-red?style=flat-square" />
  <img src="https://img.shields.io/badge/Zero_Cost-No_Paid_APIs-brightgreen?style=flat-square" />
</p>

---

## 📖 Table of Contents

- [Overview](#-overview)
- [Key Features](#-key-features)
- [System Architecture](#-system-architecture)
- [The 9-Stage Analysis Pipeline](#-the-9-stage-analysis-pipeline)
- [Multi-Agent Deep Research System (v5.0)](#-multi-agent-deep-research-system-v50)
  - [How Deep Research Works](#how-deep-research-works)
  - [Agent 1 — QueryExpansionAgent](#agent-1--queryexpansionagent)
  - [Agent 2 — ScraperAgent](#agent-2--scraperagent)
  - [Agent 3 — RAGAgent](#agent-3--ragagent)
  - [Agent 4 — VisionAgent](#agent-4--visionagent)
  - [Agent 5 — CrossReferenceAgent](#agent-5--crossreferenceagent)
  - [Agent 6 — CriticAgent](#agent-6--criticagent)
  - [Agent 7 — SynthesisAgent](#agent-7--synthesisagent)
- [Iterative Reasoning Loop — How Self-Correction Works](#-iterative-reasoning-loop--how-self-correction-works)
- [Dual Intelligence Modes](#-dual-intelligence-modes)
- [Live Streaming Dashboard](#-live-streaming-dashboard)
- [API Reference](#-api-reference)
- [Technology Stack](#-technology-stack)
- [Project Structure](#-project-structure)
- [Getting Started](#-getting-started)
- [Environment Variables](#-environment-variables)
- [Screenshots](#-screenshots)
- [How It Differs from Existing Tools](#-how-it-differs-from-existing-tools)
- [Future Scope](#-future-scope)
- [Contributing](#-contributing)
- [License](#-license)
- [Author](#-author)

---

## 🌟 Overview

**TruthLens AI** is a production-grade, autonomous misinformation detection platform engineered specifically for students, educators, and researchers. Unlike conventional fact-checkers that rely on a single lookup against a static database, TruthLens AI deploys a **7-agent autonomous research system** that iteratively investigates any claim through a **9-stage analysis pipeline**, cross-references evidence from **40+ live web sources**, and synthesizes a final credibility verdict with **inline academic-style citations**.

The platform operates on an **Actor/Critic self-correction loop** — a paradigm borrowed from reinforcement learning — where the system autonomously evaluates its own research quality after each iteration and decides whether to deepen its investigation or deliver a final verdict. This means TruthLens AI doesn't just search once; it reasons, critiques, identifies gaps, and re-searches with targeted queries until it reaches high-confidence conclusions.

### 🎯 The Problem It Solves

Misinformation spreads **6× faster than factual news** on social media (MIT, 2018). Students are particularly vulnerable because they:

- Lack the time to cross-reference multiple sources for every claim they encounter
- Often cannot distinguish between a credible `.gov` source and a look-alike blog
- Are unaware of propaganda techniques like *appeal to fear*, *bandwagon*, or *false dilemma* that are embedded in manipulative content
- Need educational guidance, not just a binary "true/false" label

TruthLens AI addresses all of these by providing a **comprehensive, evidence-based, educational analysis report** for every article or claim — not just a verdict, but the *reasoning*, the *evidence chain*, and *media literacy tips* to help students think critically.

---

## ✨ Key Features

| Feature | Description |
|---|---|
| **9-Stage Analysis Pipeline** | Text extraction → Source credibility → Domain security → NLP linguistics → Claim extraction → Fact-check RSS → Live web verification → Tone & bias analysis → Final verdict synthesis |
| **7-Agent Autonomous Deep Research** | QueryAgent, ScraperAgent, RAGAgent, VisionAgent, CrossRefAgent, CriticAgent, SynthesisAgent — each with a specialized role |
| **Iterative Self-Correction (Actor/Critic)** | Up to 3 autonomous research iterations with CriticAgent evaluating evidence quality and generating targeted feedback for the next loop |
| **Vector RAG Retrieval (ChromaDB)** | Semantic embedding and retrieval of the most relevant passages from scraped content using vector similarity |
| **Multi-Modal Vision Analysis** | OpenCV + Tesseract OCR for analyzing charts, graphs, and infographics found in web content |
| **Adversarial Query Generation** | Generates both *supporting* and *debunking* search queries to ensure balanced evidence collection |
| **Domain Authority Scoring** | 50+ pre-rated domains (`.gov`, `.edu`, Reuters, BBC, WHO, NASA) with tiered authority multipliers |
| **Propaganda & Logical Fallacy Detection** | Scans for 10 propaganda techniques: appeal to fear, bandwagon, false dilemma, ad hominem, whataboutism, straw man, and more |
| **Clickbait Pattern Recognition** | 15+ regex-based clickbait headline patterns with dynamic scoring |
| **Linguistic Readability Analysis** | Flesch-Kincaid Grade Level, Gunning Fog Index, vocabulary richness, and reading level classification |
| **Sentiment & Emotional Density** | Keyword-based polarity scoring, subjectivity analysis, and dominant emotion detection |
| **Inline Academic Citations** | Every claim in the final report is backed by `[1]`, `[2]`, `[3]` references linked to source URLs |
| **Live SSE Streaming Dashboard** | Real-time Server-Sent Events showing each agent's status, URLs being visited, iteration progress, and the Critic's evaluation — all streamed live to the UI |
| **Source Credibility Database** | 200+ pre-rated news outlets with bias direction, factual reporting score, and MBFC classification |
| **Dual-Mode Intelligence** | Works in pure **Algorithmic NLP Mode** (zero API keys) or enhanced **Nvidia NIM Mode** (Llama 3.3 70B) |
| **Zero-Cost Operation** | Core functionality requires **no paid APIs**. DuckDuckGo, Bing News RSS, and Jina AI Reader are all free |
| **Batch Analysis** | Analyze up to 5 URLs simultaneously in a single request |
| **Persistent History** | Analysis results saved to disk and survive server restarts |

---

## 🏗️ System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         TRUTHLENS AI v2.0                           │
│                    Autonomous Research Platform                     │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌───────────────┐    ┌──────────────────────────────────────────┐  │
│  │   Frontend    │    │          Backend (FastAPI)               │  │
│  │   HTML/CSS/JS │◄──►│                                          │  │
│  │   SSE Stream  │    │  ┌────────────────────────────────────┐  │  │
│  │   Dashboard   │    │  │      9-Stage Analysis Pipeline     │  │  │
│  └───────────────┘    │  │                                    │  │  │
│                       │  │  1. Text Extraction (Multi-Engine) │  │  │
│                       │  │  2. Source Credibility DB (200+)   │  │  │
│                       │  │  3. Domain Security & Trust        │  │  │
│                       │  │  4. Linguistic NLP Analysis        │  │  │
│                       │  │  5. Claim Extraction (Gemini AI)   │  │  │
│                       │  │  6. Fact-Check RSS Feeds           │  │  │
│                       │  │  7. Live Web Verification          │  │  │
│                       │  │  8. Tone & Bias Analysis           │  │  │
│                       │  │  9. Final Verdict Synthesis        │  │  │
│                       │  └────────────────────────────────────┘  │  │
│                       │                                          │  │
│                       │  ┌────────────────────────────────────┐  │  │
│                       │  │   Multi-Agent Deep Research (v5.0) │  │  │
│                       │  │                                    │  │  │
│                       │  │  ┌──────────────────────────────┐  │  │  │
│                       │  │  │    ITERATIVE REASONING LOOP  │  │  │  │
│                       │  │  │      (Max 3 Iterations)      │  │  │  │
│                       │  │  │                              │  │  │  │
│                       │  │  │ QueryAgent ──► ScraperAgent  │  │  │  │
│                       │  │  │      │              │        │  │  │  │
│                       │  │  │      ▼              ▼        │  │  │  │
│                       │  │  │ RAGAgent ◄── VisionAgent     │  │  │  │
│                       │  │  │      │                       │  │  │  │
│                       │  │  │      ▼                       │  │  │  │
│                       │  │  │ CrossRefAgent                │  │  │  │
│                       │  │  │      │                       │  │  │  │
│                       │  │  │      ▼                       │  │  │  │
│                       │  │  │ CriticAgent ──► LOOP?        │  │  │  │
│                       │  │  │      │      YES ─► Back to 1 │  │  │  │
│                       │  │  │      │      NO               │  │  │  │
│                       │  │  │      ▼                       │  │  │  │
│                       │  │  │ SynthesisAgent ─► REPORT     │  │  │  │
│                       │  │  └──────────────────────────────┘  │  │  │
│                       │  └────────────────────────────────────┘  │  │
│                       └──────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 🔬 The 9-Stage Analysis Pipeline

When a user submits a URL or raw text, TruthLens AI executes a sequential 9-stage pipeline where each stage feeds enriched data into the next. This layered approach ensures no single signal is used in isolation — the final verdict is a multi-dimensional synthesis of source reputation, linguistic patterns, factual evidence, and AI reasoning.

### Stage 1 — Article Text Extraction

**Module:** `text_extractor.py`

The first stage employs a **multi-engine extraction strategy** with intelligent fallback:

1. **Trafilatura** (primary) — A battle-tested Python library optimized for news article extraction. Strips ads, navigation, and boilerplate to extract clean article text.
2. **BeautifulSoup** (fallback) — If Trafilatura fails (e.g., paywalled or dynamically-loaded sites), falls back to raw HTML parsing with heuristic-based content detection.
3. **Direct Text Input** — Users can paste raw text directly, bypassing URL extraction entirely.

**Output:** Clean article text, title, author, publish date, word count, source domain, extraction quality score (0.0–1.0), and the engine used.

### Stage 2 — Source Credibility Database Lookup

**Module:** `source_credibility.py`

Cross-references the article's source domain against a curated database of **200+ rated news outlets**. Each outlet has:

- **Credibility Score** (0–100): Based on Media Bias/Fact Check (MBFC) methodology
- **Bias Direction**: Left, Center-Left, Center, Center-Right, Right, or Far-Left/Far-Right
- **Factual Reporting**: Very High, High, Mixed, Low, Very Low
- **Satire Flag**: Automatically short-circuits the pipeline for known satire sites (The Onion, Babylon Bee, etc.)

If a satire site is detected, the system immediately returns a "Satire" verdict without running the remaining 7 stages — a performance optimization that prevents unnecessary computation.

### Stage 3 — Domain Security & Trust Analysis

**Module:** `domain_analyzer.py`

Performs a security-focused analysis of the article's domain infrastructure:

- **HTTPS Enforcement** — Checks for valid SSL/TLS certificates
- **TLD Risk Scoring** — `.gov` and `.edu` score highest; `.info` and `.xyz` score lowest
- **Typosquatting Detection** — Flags domains that resemble known trusted domains (e.g., `bbc-news.cc` vs `bbc.com`)
- **Domain Age Heuristics** — Newly registered domains common in misinformation campaigns
- **Overall Trust Score** (0.0–1.0) with a human-readable trust level

### Stage 4 — Linguistic Analysis (NLP)

**Module:** `linguistic_analyzer.py`

A comprehensive NLP suite that analyzes the article's writing quality, emotional manipulation, and structural integrity — all without machine learning models:

| Sub-Analysis | Method | What It Detects |
|---|---|---|
| **Readability** | Flesch-Kincaid Grade Level, Gunning Fog Index | Articles written below grade-school level are often simplified for viral sharing |
| **Sentiment** | Keyword-based polarity scoring with 50+ positive/negative lexicon words | Extreme negative sentiment is a red flag for fear-based misinformation |
| **Emotional Density** | Ratio of emotional words (alarming, devastating, shocking, etc.) to total words | High emotional density suggests manipulation rather than objective reporting |
| **Clickbait Detection** | 15+ regex patterns (e.g., "You won't believe…", "One weird trick…") | Clickbait headlines are a hallmark of low-credibility content |
| **ALL-CAPS Abuse** | Ratio of fully capitalized words in the headline | Excessive capitalization is a well-documented misinformation signal |
| **Propaganda Detection** | Scans for 10 logical fallacy / propaganda technique families | Identifies appeal to fear, bandwagon, false dilemma, ad hominem, whataboutism, cherry-picking, straw man, loaded language, appeal to emotion, and appeal to authority |
| **Vocabulary Richness** | Type-token ratio (unique words / total words) | Low vocabulary richness indicates bot-generated or low-effort content |
| **Text Statistics** | Word count, sentence count, paragraph count, quoted passages, reading time | Comprehensive structural metadata |

### Stage 5 — Claim Extraction & Categorization (Gemini AI)

**Module:** `ai_analyzer.py`

Sends the article text to **Google Gemini AI** to extract the top verifiable claims. Each claim is:

- Isolated as a standalone factual statement
- Categorized by type (scientific, political, health, economic, etc.)
- Prioritized by "verifiability" — claims with specific dates, numbers, or named entities are ranked higher

The top 3 claims are forwarded to the Deep Research pipeline (Stages 6 & 7) for intensive verification.

### Stage 6 & 7 — Deep Research (Multi-Agent Verification)

**Module:** `deep_research_agent.py` + `agents/`

This is where TruthLens AI diverges dramatically from conventional fact-checkers. Instead of a simple database lookup, the system deploys a **7-agent autonomous research team** that:

1. Generates adversarial search queries (both supporting AND debunking)
2. Searches DuckDuckGo + Bing News RSS in parallel
3. Downloads and extracts full article content from 20+ sources
4. Embeds and retrieves the most relevant passages via ChromaDB vector search
5. Analyzes any charts or graphs with computer vision
6. Cross-references every piece of evidence using TF-IDF semantic similarity
7. Evaluates its own research quality with the CriticAgent
8. Loops back for more research if evidence is insufficient (up to 3 iterations)
9. Synthesizes a final verdict with weighted scoring and inline citations

> **This entire system is detailed in the [Multi-Agent Deep Research System](#-multi-agent-deep-research-system-v50) section below.**

### Stage 8 — Deep Tone & Bias Analysis (Gemini AI)

**Module:** `ai_analyzer.py`

A second Gemini AI pass that performs deep qualitative analysis:

- **Overall Tone Classification** — Objective, persuasive, sensational, inflammatory, satirical
- **Bias Direction & Intensity** — Political leaning with confidence score
- **Clickbait Score** — AI-assessed clickbait likelihood (complements Stage 4's rule-based detection)
- **Propaganda Techniques** — AI-identified manipulation tactics with specific text excerpts
- **Emotional Manipulation Score** — How strongly the article appeals to emotions rather than facts

### Stage 9 — Final Multi-Dimensional Verdict Synthesis (Gemini AI)

**Module:** `ai_analyzer.py`

The culminating stage where Gemini AI synthesizes all 8 prior stages into a single, comprehensive verdict:

- **Credibility Score** (0–100): A weighted composite of source trust, linguistic quality, factual verification, and tone objectivity
- **Credibility Label**: `Highly Credible` / `Mostly Credible` / `Mixed Credibility` / `Low Credibility` / `Not Credible` / `Satire`
- **Credibility Breakdown**: Individual scores for each dimension
- **Detailed Explanation**: Multi-paragraph reasoning with specific evidence
- **Share Verdict**: `safe_to_share` / `share_with_caution` / `do_not_share`
- **Student Recommendation**: Actionable advice
- **Media Literacy Tip**: Educational content to build critical thinking skills

---

## 🤖 Multi-Agent Deep Research System (v5.0)

The Multi-Agent Deep Research System is the intellectual core of TruthLens AI. It implements an **autonomous, iterative, multi-agent architecture** inspired by modern AI research paradigms:

- **Multi-Agent Cooperation** (like AutoGPT/CrewAI) — 7 specialized agents working in concert
- **Actor/Critic Self-Correction** (from Reinforcement Learning) — The CriticAgent evaluates research quality and triggers re-search loops
- **Retrieval-Augmented Generation (RAG)** — ChromaDB vector store for semantic passage retrieval
- **Adversarial Search Strategy** — Deliberately searches for both confirming AND disconfirming evidence

### How Deep Research Works

When a claim enters the Deep Research system, it goes through the following orchestrated workflow:

```
                        ┌──────────────────────────┐
                        │      INPUT: Claim        │
                        └─────────┬────────────────┘
                                  │
                    ┌─────────────▼────────────────────┐
                    │      ITERATION LOOP (1–3)        │
                    │                                  │
                    │  ┌────────────────────────────┐  │
                    │  │ 1. QueryExpansionAgent     │  │
                    │  │ Decomposes claim → YAKE    │  │
                    │  │ keywords → synonym expand  │  │
                    │  │ → adversarial queries      │  │
                    │  └────────────┬───────────────┘  │
                    │               │                  │
                    │  ┌────────────▼───────────────┐  │
                    │  │ 2. ScraperAgent            │  │
                    │  │ DuckDuckGo + Bing RSS →    │  │
                    │  │ Jina Reader + Trafilatura  │  │
                    │  │ + Playwright fallback      │  │
                    │  └────────────┬───────────────┘  │
                    │               │                  │
                    │  ┌────────────▼───────────────┐  │
                    │  │ 3. RAGAgent (if ≥5 docs)   │  │
                    │  │ ChromaDB embedding →       │  │
                    │  │ semantic retrieval         │  │
                    │  └────────────┬───────────────┘  │
                    │               │                  │
                    │  ┌────────────▼───────────────┐  │
                    │  │ 4. VisionAgent (iter 1)    │  │
                    │  │ OpenCV + Tesseract OCR →   │  │
                    │  │ chart/graph analysis       │  │
                    │  └────────────┬───────────────┘  │
                    │               │                  │
                    │  ┌────────────▼───────────────┐  │
                    │  │ 5. CrossReferenceAgent     │  │
                    │  │ TF-IDF vectorization →     │  │
                    │  │ cosine similarity →        │  │
                    │  │ stance detection           │  │
                    │  └────────────┬───────────────┘  │
                    │               │                  │
                    │  ┌────────────▼───────────────┐  │
                    │  │ 6. CriticAgent             │  │
                    │  │ 4-check evaluation:        │  │
                    │  │ Coverage ✓ Balance ✓      │  │
                    │  │ Authority ✓ Confidence ✓  │  │
                    │  │                            │  │
                    │  │ Decision: COMPLETE or      │  │
                    │  │ NEEDS_MORE_RESEARCH        │  │
                    │  └────────────┬───────────────┘  │
                    │               │                  │
                    │         ┌─────▼─────┐            │
                    │         │ COMPLETE? │            │
                    │         └─────┬─────┘            │
                    │          NO   │   YES            │
                    │               │                  │
                    │    ┌──────────┘ └──────────┐     │
                    │    │                       │     │
                    │    ▼                       ▼     │
                    │ [LOOP BACK]         [EXIT LOOP]  │
                    │                                  │
                    └──────────────────────────────────┘
                                  │
                    ┌─────────────▼────────────────────┐
                    │ 7. SynthesisAgent                │
                    │ Weighted scoring + inline        │
                    │ citations → FINAL REPORT         │
                    └──────────────────────────────────┘
```

---

### Agent 1 — QueryExpansionAgent

**File:** `agents/query_agent.py`  
**Role:** Claim decomposition, keyword extraction, and adversarial query generation

The QueryExpansionAgent is the first agent in each iteration. Its job is to transform a natural-language claim into a set of **targeted, adversarial search queries** that will maximize the chance of finding both supporting and contradicting evidence.

**How it works:**

1. **Claim Decomposition** — Breaks the claim into subject / predicate / object using regex-based verb phrase matching
2. **YAKE Keyword Extraction** — Uses the YAKE (Yet Another Keyword Extractor) unsupervised algorithm to extract the top 8 keywords weighted by statistical significance
3. **Synonym Expansion** — Maps extracted keywords against a synonym dictionary (e.g., "vaccine" → "vaccination", "immunization"; "covid" → "covid-19", "coronavirus", "sars-cov-2")
4. **Adversarial Query Generation** — Generates three categories of queries:
   - **Supporting queries** — `"{claim} confirmed verified"`, `"{keywords} scientific study"`
   - **Debunking queries** — `"{claim} false debunked"`, `"{keywords} fake misinformation"`, `"{keywords} snopes politifact"`
   - **Neutral queries** — `"{keywords} explained"`, `"{keywords} history facts"`

**On iterations 2+**, the QueryAgent receives **structured feedback from the CriticAgent** and generates targeted queries to fill specific gaps (e.g., "Need more .gov sources" → generates `site:gov` queries; "All evidence supports, need counter-evidence" → generates debunking-focused queries).

---

### Agent 2 — ScraperAgent

**File:** `agents/scraper_agent.py`  
**Role:** Parallel web search, content downloading, and quality scoring

The ScraperAgent takes the queries from QueryAgent and aggressively fetches web content from multiple search engines in parallel.

**Search Engines (all free, no API key required):**

| Engine | Method | Max Results |
|---|---|---|
| **DuckDuckGo** | Python `ddgs` library | 8 per query |
| **Bing News RSS** | RSS feed parsing via `feedparser` | 6 per query |

**Content Extraction (3-tier fallback):**

1. **Jina AI Reader** (primary) — Cloud-based reader that returns clean markdown from any URL
2. **Trafilatura** (fallback) — Local Python extraction library
3. **Playwright Headless Browser** (last resort) — For JavaScript-heavy sites that neither Jina nor Trafilatura can handle

**Domain Authority Scoring:**

Every scraped URL is assigned an authority score from a tiered lookup table:

| Tier | Domains | Authority Score |
|---|---|---|
| **Tier 1** | `.gov`, `.mil`, WHO, CDC, NASA | 0.95 – 1.00 |
| **Tier 2** | Reuters, AP News, BBC, Nature, Science | 0.87 – 0.93 |
| **Tier 3** | Snopes, PolitiFact, FactCheck.org, Wikipedia | 0.80 – 0.90 |
| **Tier 4** | `.org`, `.net`, `.com`, `.io` (generic TLDs) | 0.40 – 0.62 |

**Dynamic Content Quality Scoring:**

Beyond domain authority, each downloaded article is scored on content quality:

- **Length bonus** — 500+ words scores higher (more informative)
- **Sentence structure** — Average sentence length between 10–30 words indicates well-written content
- **Low link density** — High link density suggests spam or navigation pages
- **Paragraph structure** — 3+ paragraphs with 50+ characters each
- **Low repetition** — High unique-word ratio indicates non-bot-generated content

**Output:** Up to 20 enriched documents with content, authority scores, quality scores, and metadata.

---

### Agent 3 — RAGAgent

**File:** `agents/rag_agent.py`  
**Role:** Semantic embedding and vector retrieval of relevant passages

The RAGAgent (Retrieval-Augmented Generation) activates when **5+ documents** have been collected. It uses **ChromaDB** — an open-source vector database — to:

1. **Chunk** all downloaded content into overlapping passages
2. **Embed** each chunk using `sentence-transformers` (all-MiniLM-L6-v2) into a 384-dimensional vector space
3. **Query** the vector store with the original claim to retrieve the **top-K most semantically relevant passages**
4. Return enriched documents ranked by semantic similarity to the claim

This ensures the CrossReferenceAgent works with the most relevant excerpts rather than full articles, dramatically improving stance detection accuracy.

---

### Agent 4 — VisionAgent

**File:** `agents/vision_agent.py`  
**Role:** Multi-modal analysis of charts, graphs, and infographics

The VisionAgent runs on the **first iteration only** and analyzes visual content found in scraped web pages:

- **OpenCV** — Image processing, chart structure detection, axis extraction
- **Tesseract OCR** — Text extraction from graph labels, chart titles, and data annotations
- **Statistical Anomaly Detection** — Flags manipulated axes, truncated scales, or misleading visual representations

This is particularly important for health and science claims where misleading graphs are frequently used to support false narratives.

---

### Agent 5 — CrossReferenceAgent

**File:** `agents/cross_reference_agent.py`  
**Role:** Semantic stance detection using TF-IDF cosine similarity

The CrossReferenceAgent is the evidence evaluation engine. For each document, it:

1. **Vectorizes** both the claim and the document content using **TF-IDF** (Term Frequency–Inverse Document Frequency)
2. Computes **cosine similarity** between the claim vector and the document vector
3. Performs **stance detection** — classifies each piece of evidence as:
   - **SUPPORTS** — Content corroborates the claim
   - **CONTRADICTS** — Content refutes the claim
   - **IRRELEVANT** — Content is unrelated despite keyword overlap
4. Assigns a **stance confidence score** (0.0–1.0) based on semantic overlap strength

**Output:** An evidence chain where each entry contains:

```json
{
  "source_name": "Reuters",
  "source_url": "https://reuters.com/...",
  "domain": "reuters.com",
  "domain_authority": 0.93,
  "relevant_quote": "The WHO confirmed that...",
  "tfidf_similarity": 0.78,
  "stance": "SUPPORTS",
  "stance_confidence": 0.85,
  "supports_claim": true,
  "contradicts_claim": false,
  "is_irrelevant": false
}
```

---

### Agent 6 — CriticAgent

**File:** `agents/critic_agent.py`  
**Role:** Research quality evaluation and self-correction decision-making

The CriticAgent is the **"brain"** of the iterative loop. After each iteration, it evaluates whether the current evidence is sufficient to render a confident verdict, or whether the system needs to loop back and research more.

**Four Quality Checks:**

| Check | Threshold | What It Evaluates |
|---|---|---|
| **Coverage** | ≥ 5 relevant sources | Do we have enough total sources to be confident? |
| **Balance** | Evidence on both sides | Is the evidence one-sided, or do we have both supporting and contradicting perspectives? |
| **Authority** | ≥ 2 high-authority sources (≥ 0.80) | Do we have evidence from trusted domains (.gov, .edu, Reuters, BBC)? |
| **Confidence** | Weighted ratio ≥ 0.40 | Is the evidence so overwhelmingly one-sided that we can stop early? |

**Decision Logic:**

```
IF iteration == max_iterations (3):
    → FORCE COMPLETE (prevent infinite loops)

ELSE IF confidence_check PASSED AND coverage_check PASSED:
    → COMPLETE (high confidence with sufficient evidence)

ELSE IF ALL 4 checks PASSED:
    → COMPLETE (research is thorough)

ELSE:
    → NEEDS_MORE_RESEARCH
    → Generate targeted feedback for QueryAgent:
      • "All evidence supports. Search for debunking evidence."
      • "No high-authority sources. Try .gov and .edu domains."
      • "Only 3 relevant sources. Need more coverage."
```

**Gap Detection:** The CriticAgent also identifies specific unanswered sub-questions — for example, if a time-sensitive claim lacks date-stamped evidence, or if named entities in the claim aren't covered by any source.

---

### Agent 7 — SynthesisAgent

**File:** `agents/synthesis_agent.py`  
**Role:** Final verdict computation with weighted scoring and inline citations

The SynthesisAgent is the final agent that runs **after the iterative loop completes**. It:

1. **Deduplicates** evidence across all iterations (by URL + quote fingerprint)
2. **Ranks** evidence by a composite quality score: `authority × similarity × stance_confidence`
3. **Caps** at the top 20 highest-quality evidence pieces
4. **Computes the weighted verdict score** using the formula:

```
For each relevant evidence piece:
    weight = authority_tier_multiplier × max(similarity, 0.2) × max(confidence, 0.3)

    If SUPPORTS: weighted_support += weight
    If CONTRADICTS: weighted_contradict += weight
    total_weight += weight

raw_ratio = (weighted_support - weighted_contradict) / total_weight
normalized_ratio = (raw_ratio + 1.0) / 2.0    // Maps [-1, +1] → [0, 1]
final_score = normalized_ratio × 100
```

**Authority Tier Multipliers:**

| Tier | Authority Range | Weight Multiplier |
|---|---|---|
| Tier 1 (Government/Science) | ≥ 0.90 | **3.0×** |
| Tier 2 (Tier-1 News) | ≥ 0.80 | **2.0×** |
| Tier 3 (Wikipedia/.org) | ≥ 0.60 | **1.5×** |
| Tier 4 (Everything else) | < 0.60 | **1.0×** |

This means a single Reuters source (3.0× multiplier) outweighs 3 random blog posts (1.0× each).

**Verdict Classification:**

| Score Range | Verdict |
|---|---|
| 80 – 100 | `TRUE` |
| 65 – 79 | `LIKELY_TRUE` |
| 45 – 64 | `DISPUTED` |
| 25 – 44 | `LIKELY_FALSE` |
| 0 – 24 | `FALSE` |

**Citation System:** Every evidence piece is assigned a citation number `[1]`, `[2]`, etc. The final summary includes inline references:

> *"Evidence strongly contradicts this claim [1]. Multiple health organizations have confirmed that this substance is toxic [2], [3]. Only one low-authority blog supports the claim [4]."*

---

## 🔄 Iterative Reasoning Loop — How Self-Correction Works

The iterative reasoning loop is what makes TruthLens AI's Deep Research fundamentally different from a single-pass fact-checker. Here's a concrete example:

**Claim:** *"Drinking bleach cures COVID-19"*

**Iteration 1:**
- QueryAgent generates 14 queries (5 supporting, 6 debunking, 3 neutral)
- ScraperAgent finds 18 unique sources, downloads content from 12
- CrossRefAgent classifies: 0 supports, 8 contradicts, 4 irrelevant
- CriticAgent evaluates:
  - ✅ Coverage: 8 relevant sources (≥ 5 threshold)
  - ❌ Balance: 0 supporting sources (need counter-evidence to be thorough)
  - ✅ Authority: CDC.gov and WHO.int found (≥ 2 high-authority)
  - ✅ Confidence: 1.00 ratio (overwhelmingly one-sided)
- **Decision:** `COMPLETE` (high confidence + good coverage overrides balance gap)

**Iteration 1 is enough** because the evidence is overwhelmingly one-sided from high-authority sources. But for more ambiguous claims:

**Claim:** *"Remote work increases productivity"*

**Iteration 1:**
- ScraperAgent finds 10 sources, downloads 7
- CrossRefAgent: 5 supports, 0 contradicts, 2 irrelevant
- CriticAgent:
  - ✅ Coverage: 5 relevant
  - ❌ Balance: 0 contradicting
  - ❌ Authority: No .gov or .edu sources
  - ✅ Confidence: 1.00 (but one-sided)
- **Decision:** `NEEDS_MORE_RESEARCH`
- **Feedback:** *"All evidence supports. Search for contradicting evidence. Need .gov/.edu sources."*

**Iteration 2:**
- QueryAgent generates targeted debunking queries: `"remote work productivity decline" site:edu`
- ScraperAgent finds 8 new sources
- CrossRefAgent: +3 contradicts, +2 supports
- CriticAgent:
  - ✅ Coverage: 10 relevant
  - ✅ Balance: 7 support vs 3 contradict
  - ✅ Authority: Stanford.edu study found
  - ✅ Confidence: 0.58 ratio
- **Decision:** `COMPLETE`

The system autonomously deepened its research to produce a balanced, well-evidenced verdict.

---

## 🧠 Dual Intelligence Modes

TruthLens AI operates in two modes depending on available API keys:

### Mode 1: Algorithmic NLP Mode (Default — Zero API Keys)

When no `NVIDIA_API_KEY` is configured, the entire Deep Research system runs on **pure algorithmic NLP**:

- **YAKE** for keyword extraction
- **TF-IDF + Cosine Similarity** for stance detection
- **Rule-based** propaganda, clickbait, and sentiment detection
- **Deterministic** scoring formulas for verdict computation

This mode is **100% free**, **100% reproducible**, and works offline after initial package installation.

### Mode 2: Nvidia NIM Agentic Mode (Enhanced — With API Key)

When `NVIDIA_API_KEY` is set, all 7 agents are enhanced with **Meta Llama 3.3 70B** running on Nvidia's NIM infrastructure:

- QueryAgent uses LLM for smarter query generation
- CriticAgent uses LLM for nuanced quality evaluation
- SynthesisAgent uses LLM for natural-language verdict summaries with richer inline citations

The algorithmic pipeline serves as a **fallback** — if the LLM call fails for any reason, each agent seamlessly degrades to its algorithmic implementation.

---

## 📡 Live Streaming Dashboard

The frontend connects to the backend via **Server-Sent Events (SSE)** on the `/api/deep-research/stream` endpoint. Every agent action is streamed in real-time:

| Event Type | Description |
|---|---|
| `iteration_start` | New research iteration begins (1/3, 2/3, 3/3) |
| `agent_status` | Agent starts running, progress updates, or completes |
| `query_generated` | Each search query generated by QueryAgent |
| `url_visiting` | ScraperAgent starts downloading a URL |
| `url_analyzed` | URL content successfully extracted with quality score |
| `url_failed` | URL extraction failed |
| `critic_evaluation` | CriticAgent's 4-check evaluation with pass/fail for each |
| `synthesis_progress` | Live score updates during verdict computation |
| `complete` | Final report with verdict, citations, and recommendations |

The dashboard renders each agent as a **live status badge** (🔴 Idle → 🟡 Running → 🟢 Complete) with real-time counters for sources visited, evidence found, and the current iteration number.

---

## 📋 API Reference

| Endpoint | Method | Description |
|---|---|---|
| `/` | `GET` | Serves the frontend dashboard UI |
| `/api/health` | `GET` | Service health check with status of all subsystems |
| `/api/analyze/url` | `POST` | Full 9-stage analysis of a news article by URL |
| `/api/analyze/text` | `POST` | Full 9-stage analysis of raw pasted text |
| `/api/analyze/batch` | `POST` | Batch analysis of up to 5 URLs simultaneously |
| `/api/deep-research` | `POST` | Run deep research on a single claim (non-streaming) |
| `/api/deep-research/stream` | `POST` | Run deep research with live SSE event streaming |
| `/api/sources/lookup?domain=` | `GET` | Look up a domain in the credibility database |
| `/api/sources/stats` | `GET` | Get source database statistics |
| `/api/history?limit=20` | `GET` | Retrieve analysis history (most recent first) |
| `/docs` | `GET` | Interactive Swagger UI API documentation |
| `/redoc` | `GET` | ReDoc API documentation |

---

## 🛠️ Technology Stack

### Backend

| Technology | Purpose |
|---|---|
| **Python 3.10+** | Core runtime |
| **FastAPI** | Async REST API framework with automatic OpenAPI docs |
| **Uvicorn** | ASGI server with hot-reload |
| **Google Gemini AI** | Claim extraction, tone analysis, and verdict synthesis (Stages 5, 8, 9) |
| **ChromaDB** | Vector database for RAG semantic retrieval |
| **Sentence-Transformers** | Text embedding model (all-MiniLM-L6-v2) |
| **Scikit-learn** | TF-IDF vectorization and cosine similarity |
| **YAKE** | Unsupervised keyword extraction |
| **NLTK / TextBlob** | NLP tokenization and text processing |
| **Playwright** | Headless browser for JavaScript-heavy site scraping |
| **OpenCV** | Image processing for chart/graph analysis |
| **Pytesseract** | OCR text extraction from images |
| **Trafilatura** | Web content extraction and cleaning |
| **BeautifulSoup4** | HTML parsing fallback |
| **HTTPX** | Async HTTP client for parallel requests |
| **DuckDuckGo Search (ddgs)** | Free web search (no API key) |
| **Feedparser** | Bing News RSS feed parsing |
| **Jina AI Reader** | Cloud content extraction (free, no key) |

### Frontend

| Technology | Purpose |
|---|---|
| **HTML5** | Semantic page structure |
| **CSS3** | Custom styling with glassmorphism, gradients, and micro-animations |
| **Vanilla JavaScript** | SSE client, DOM manipulation, dynamic rendering |
| **Server-Sent Events** | Real-time streaming of research progress |

### Optional Enhancement

| Technology | Purpose |
|---|---|
| **Nvidia NIM API** | Llama 3.3 70B for enhanced agent intelligence |
| **OpenAI Python SDK** | Client for Nvidia NIM API (OpenAI-compatible endpoint) |

---

## 📁 Project Structure

```
TruthLens-AI/
├── README.md                          # This file
├── Future Scope.md                    # Planned enhancements
├── .gitignore                         # Git ignore rules
│
├── frontend/                          # Client-side application
│   ├── index.html                     # Main dashboard UI (32 KB)
│   ├── style.css                      # Premium CSS with animations (60 KB)
│   ├── script.js                      # SSE client, rendering logic (59 KB)
│   └── logo.png                       # TruthLens AI logo
│
└── backend/                           # Server-side application
    ├── main.py                        # FastAPI app, routes, 9-stage pipeline
    ├── requirements.txt               # Python dependencies
    ├── .env.example                   # Environment variable template
    ├── analysis_history.json          # Persisted analysis results
    │
    └── utils/                         # Analysis modules
        ├── __init__.py
        ├── text_extractor.py          # Stage 1: Multi-engine article extraction
        ├── source_credibility.py      # Stage 2: 200+ source credibility database
        ├── domain_analyzer.py         # Stage 3: Domain security & trust
        ├── linguistic_analyzer.py     # Stage 4: NLP readability, sentiment, propaganda
        ├── ai_analyzer.py             # Stages 5, 8, 9: Gemini AI analysis
        ├── free_factcheck.py          # RSS fact-check feed scanner
        ├── free_web_search.py         # DuckDuckGo + Jina search
        ├── deep_research_agent.py     # Multi-Agent orchestrator (v5.0)
        ├── content_extractor.py       # Content extraction utilities
        ├── entity_extractor.py        # Named entity extraction
        ├── web_searcher.py            # Web search utilities
        ├── search_orchestrator.py     # Search coordination
        ├── url_ranker.py              # URL relevance ranking
        ├── bm25_ranker.py             # BM25 ranking algorithm
        ├── corroboration_scorer.py    # Evidence corroboration scoring
        ├── report_builder.py          # Report generation utilities
        │
        └── agents/                    # 7 Autonomous Research Agents
            ├── __init__.py
            ├── query_agent.py         # Agent 1: Query expansion
            ├── scraper_agent.py       # Agent 2: Web scraping
            ├── rag_agent.py           # Agent 3: Vector RAG retrieval
            ├── vision_agent.py        # Agent 4: Chart/graph analysis
            ├── cross_reference_agent.py # Agent 5: Stance detection
            ├── critic_agent.py        # Agent 6: Actor/Critic evaluation
            ├── synthesis_agent.py     # Agent 7: Final verdict synthesis
            ├── browser_agent.py       # Playwright browser automation
            └── llm_utils.py           # Nvidia NIM client configuration
```

---

## 🚀 Getting Started

### Prerequisites

- **Python 3.10+** installed
- **Git** installed
- A **Gemini API key** from [Google AI Studio](https://aistudio.google.com/app/apikey) (free tier available)

### Installation

**1. Clone the repository:**

```bash
git clone https://github.com/yourusername/TruthLens-AI.git
cd TruthLens-AI
```

**2. Create and activate a virtual environment:**

```bash
# Windows
cd backend
python -m venv venv
venv\Scripts\activate

# macOS / Linux
cd backend
python3 -m venv venv
source venv/bin/activate
```

**3. Install dependencies:**

```bash
pip install -r backend/requirements.txt
```

**4. Install Playwright browsers (for JS-heavy site scraping):**

```bash
playwright install chromium
```

**5. Configure environment variables:**

```bash
cp backend/.env.example backend/.env
```

Edit `backend/.env` and add your Gemini API key:

```env
GEMINI_API_KEY=your_gemini_api_key_here
```

`NVIDIA_API_KEY` is optional and only required for enhanced Nvidia NIM agentic mode.

**6. Start the server:**

```bash
cd backend
python main.py
```

**7. Open the dashboard:**

Navigate to [http://localhost:8000](http://localhost:8000) in your browser.

---

## 🔑 Environment Variables

| Variable | Required | Description |
|---|---|---|
| `GEMINI_API_KEY` | ✅ Yes | Google Gemini API key for claim extraction, tone analysis, and verdict synthesis (Stages 5, 8, 9) |
| `NVIDIA_API_KEY` | ❌ Optional | Nvidia NIM API key for enhanced Llama 3.3 70B agent intelligence |

> `backend/.env` is ignored by `.gitignore`; do not commit actual API keys or history data.

> **Note:** The Deep Research system (Stages 6 & 7) works entirely without API keys using DuckDuckGo, Bing News RSS, and Jina AI Reader — all free services.

---

## 📸 Screenshots

> **Dashboard:** The main interface features a clean, modern design with a glassmorphism input panel, real-time agent status badges, and a dynamic confidence ring that animates as the analysis progresses.

> **Deep Research View:** The live research panel streams each agent's activity in real-time — URLs being visited flash on screen, the Critic's evaluation appears with ✅/❌ indicators for each check, and the final verdict materializes with inline citation links.

---

## 🏆 How It Differs from Existing Tools

| Feature | Google Fact Check | Snopes | TruthLens AI |
|---|---|---|---|
| Automated analysis | ❌ Manual reviews | ❌ Manual reviews | ✅ Fully autonomous |
| Multi-source evidence | ❌ Single source | ❌ Single source | ✅ 40+ sources per claim |
| Iterative self-correction | ❌ | ❌ | ✅ Up to 3 iterations |
| Inline citations | ❌ | ✅ Manual | ✅ Auto-generated `[1][2][3]` |
| Linguistic analysis | ❌ | ❌ | ✅ Readability, sentiment, propaganda |
| Domain trust scoring | ❌ | ❌ | ✅ 50+ tiered domains |
| Live streaming dashboard | ❌ | ❌ | ✅ Real-time SSE |
| Student-focused education | ❌ | Partial | ✅ Media literacy tips |
| Cost | Free | Free | ✅ Free (core pipeline) |

---

## 🔮 Future Scope

- **Chrome & Firefox Browser Extensions** — Right-click any suspicious text or social media link to instantly trigger deep research verification without leaving the current tab
- **Advanced LMS Portal Integration** — Plugin integrations with Canvas, Blackboard, and Moodle to auto-generate media literacy worksheets and interactive grading quizzes based on recent news trends
- **Multilingual & Multi-Modal Processing** — Expand deep research architecture to verify non-English articles and detect deepfake media (images, audio, video)
- **Decentralized Fact-Checking Network** — Blockchain-backed ledger of verified claims to crowd-source credibility ratings and prevent single points of failure

---

## 🤝 Contributing

Contributions are welcome! To contribute:

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/your-feature-name`
3. Commit your changes: `git commit -m "Add your feature"`
4. Push to the branch: `git push origin feature/your-feature-name`
5. Open a Pull Request

Please ensure your code follows the existing architecture patterns and includes appropriate docstrings.

---

## 📄 License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.

---

## 👤 Author

**Gugulothu Bhavith**

Built as part of the **IBM SkillsBuild Internship Program** — a project focused on applying AI and advanced NLP techniques to solve real-world misinformation challenges for students.

---

<p align="center">
  <strong>⭐ If this project helped you, please consider giving it a star on GitHub!</strong>
</p>

<p align="center">
  <em>TruthLens AI — Because the truth deserves better than a single Google search.</em>
</p>
