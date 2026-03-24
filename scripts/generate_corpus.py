"""
Generates a synthetic corpus of 10,000 documents for Rankforge.

Each document is a short paragraph on one of ~20 topic clusters (ML, databases,
distributed systems, algorithms, etc.). This produces realistic TF-IDF
distributions: high within-topic term overlap, low across-topic overlap.

Outputs:
  data/generated/docs/{0..9999}.txt
  data/generated/metadata.csv
  data/generated/edges.csv

Usage:
  python scripts/generate_corpus.py           # 10,000 docs
  python scripts/generate_corpus.py 500       # 500 docs (quick test)
"""
from __future__ import annotations

import csv
import os
import random
import sys
from pathlib import Path

TOPICS = [
    {
        "name": "machine_learning",
        "title_templates": [
            "Introduction to {subtopic}",
            "{subtopic} in Machine Learning",
            "Understanding {subtopic}",
            "A Survey of {subtopic}",
            "Practical {subtopic} Techniques",
        ],
        "subtopics": [
            "neural networks", "gradient descent", "backpropagation",
            "overfitting", "regularization", "cross-validation",
            "feature engineering", "ensemble methods", "transfer learning",
            "hyperparameter tuning",
        ],
        "terms": [
            "neural", "network", "learning", "training", "model", "gradient",
            "backpropagation", "loss", "epoch", "batch", "weight", "bias",
            "activation", "layer", "deep", "supervised", "unsupervised",
            "classification", "regression", "feature", "overfitting",
            "regularization", "dropout", "normalization", "optimizer",
        ],
        "sentences": [
            "Neural networks learn by adjusting weights through backpropagation.",
            "Gradient descent minimizes the loss function iteratively.",
            "Overfitting occurs when a model memorizes training data.",
            "Regularization techniques like dropout prevent overfitting.",
            "Transfer learning reuses pretrained models for new tasks.",
            "Feature engineering transforms raw data into useful inputs.",
            "Cross-validation estimates model performance on unseen data.",
            "Batch normalization stabilizes training in deep networks.",
            "The learning rate controls how fast a model updates its weights.",
            "Ensemble methods combine multiple models to reduce variance.",
        ],
    },
    {
        "name": "information_retrieval",
        "title_templates": [
            "{subtopic} in Information Retrieval",
            "How {subtopic} Works",
            "{subtopic}: A Practical Overview",
            "Improving Search with {subtopic}",
            "The Role of {subtopic} in Search",
        ],
        "subtopics": [
            "TF-IDF", "BM25", "cosine similarity", "inverted index",
            "query expansion", "relevance feedback", "document ranking",
            "term weighting", "vector space model", "language models",
        ],
        "terms": [
            "search", "index", "query", "term", "document", "ranking",
            "relevance", "retrieval", "inverted", "posting", "tfidf",
            "cosine", "similarity", "weight", "frequency", "idf",
            "tokenize", "stemming", "stopword", "corpus", "vocabulary",
        ],
        "sentences": [
            "TF-IDF weights reflect how important a term is to a document.",
            "An inverted index maps each term to the documents containing it.",
            "Cosine similarity measures the angle between query and document vectors.",
            "BM25 is a probabilistic ranking function used in modern search engines.",
            "Query expansion adds related terms to improve recall.",
            "IDF penalizes terms that appear in many documents.",
            "A posting list stores document IDs for each indexed term.",
            "Stemming reduces words to their root form for better matching.",
            "Stopwords like 'the' and 'is' are often filtered out before indexing.",
            "The vector space model represents documents as numeric vectors.",
        ],
    },
    {
        "name": "distributed_systems",
        "title_templates": [
            "{subtopic} in Distributed Systems",
            "Designing for {subtopic}",
            "{subtopic}: Concepts and Tradeoffs",
            "How {subtopic} Enables Scale",
            "Fault Tolerance with {subtopic}",
        ],
        "subtopics": [
            "sharding", "replication", "consensus", "fault tolerance",
            "load balancing", "partitioning", "eventual consistency",
            "CAP theorem", "leader election", "distributed caching",
        ],
        "terms": [
            "shard", "replica", "node", "partition", "cluster", "distributed",
            "consistency", "availability", "fault", "tolerance", "latency",
            "throughput", "horizontal", "scaling", "leader", "follower",
            "consensus", "quorum", "replication", "hash", "routing",
        ],
        "sentences": [
            "Sharding splits data across multiple nodes to distribute load.",
            "Replication copies data to multiple nodes for fault tolerance.",
            "The CAP theorem says you can only have two of consistency, availability, and partition tolerance.",
            "Load balancing distributes requests evenly across servers.",
            "Eventual consistency allows temporary divergence between replicas.",
            "Leader election chooses a single node to coordinate writes.",
            "Consistent hashing minimizes data movement when nodes are added or removed.",
            "A quorum requires a majority of nodes to agree before committing.",
            "Horizontal scaling adds more machines instead of upgrading existing ones.",
            "Fault tolerance ensures the system continues operating despite failures.",
        ],
    },
    {
        "name": "databases",
        "title_templates": [
            "{subtopic} in Database Systems",
            "How {subtopic} Works in SQLite",
            "Understanding {subtopic}",
            "{subtopic} for High-Performance Storage",
            "Database {subtopic} Explained",
        ],
        "subtopics": [
            "indexing", "B-tree", "WAL mode", "query optimization",
            "transactions", "ACID properties", "normalization",
            "full-text search", "SQLite internals", "connection pooling",
        ],
        "terms": [
            "database", "sqlite", "index", "query", "table", "row",
            "column", "transaction", "commit", "rollback", "btree",
            "wal", "journal", "schema", "primary", "foreign", "key",
            "join", "select", "insert", "acid", "lock", "cursor",
        ],
        "sentences": [
            "SQLite uses a B-tree structure to store and retrieve rows efficiently.",
            "WAL mode allows concurrent reads while a write is in progress.",
            "An index speeds up queries but adds overhead on writes.",
            "ACID transactions guarantee atomicity, consistency, isolation, and durability.",
            "Query optimization chooses the most efficient execution plan.",
            "Full-text search indexes word positions for fast keyword lookups.",
            "Normalization reduces redundancy by splitting data into related tables.",
            "A primary key uniquely identifies each row in a table.",
            "Connection pooling reuses database connections to reduce overhead.",
            "SQLite stores the entire database in a single file on disk.",
        ],
    },
    {
        "name": "algorithms",
        "title_templates": [
            "{subtopic} Algorithms Explained",
            "How {subtopic} Works",
            "Complexity of {subtopic}",
            "Practical {subtopic} in Software",
            "{subtopic}: Time and Space Tradeoffs",
        ],
        "subtopics": [
            "sorting", "graph traversal", "dynamic programming",
            "hashing", "binary search", "greedy algorithms",
            "divide and conquer", "breadth-first search",
            "depth-first search", "shortest path",
        ],
        "terms": [
            "algorithm", "complexity", "runtime", "space", "sort",
            "search", "graph", "tree", "hash", "heap", "queue",
            "stack", "recursion", "memoization", "greedy", "dynamic",
            "divide", "conquer", "bfs", "dfs", "path", "cycle",
        ],
        "sentences": [
            "Quicksort partitions arrays recursively with average O(n log n) time.",
            "Dynamic programming breaks problems into overlapping subproblems.",
            "BFS explores a graph level by level using a queue.",
            "A hash table provides O(1) average-case lookup by key.",
            "Binary search finds an element in a sorted array in O(log n) time.",
            "Greedy algorithms make locally optimal choices at each step.",
            "DFS explores as deep as possible before backtracking.",
            "Dijkstra's algorithm finds shortest paths in a weighted graph.",
            "Memoization stores results of expensive function calls.",
            "Divide and conquer splits a problem into independent subproblems.",
        ],
    },
    {
        "name": "web_apis",
        "title_templates": [
            "Building {subtopic} APIs",
            "{subtopic} in Modern Web Services",
            "Designing {subtopic} Endpoints",
            "{subtopic} Best Practices",
            "FastAPI and {subtopic}",
        ],
        "subtopics": [
            "REST", "FastAPI", "async endpoints", "request validation",
            "authentication", "rate limiting", "pagination",
            "OpenAPI", "middleware", "dependency injection",
        ],
        "terms": [
            "api", "endpoint", "request", "response", "http",
            "fastapi", "async", "await", "route", "handler",
            "middleware", "authentication", "token", "header",
            "status", "json", "schema", "validation", "pydantic",
        ],
        "sentences": [
            "FastAPI automatically generates OpenAPI documentation from type hints.",
            "Async endpoints allow handling many requests concurrently without blocking.",
            "Request validation with Pydantic catches bad input before it reaches business logic.",
            "Middleware can log requests, add headers, or enforce authentication.",
            "Dependency injection in FastAPI manages shared resources like database connections.",
            "Rate limiting protects APIs from abuse by capping request frequency.",
            "Pagination divides large result sets into pages to reduce response size.",
            "JWT tokens allow stateless authentication across services.",
            "HTTP status codes communicate the outcome of API requests.",
            "REST conventions use nouns for resources and HTTP verbs for actions.",
        ],
    },
    {
        "name": "graph_theory",
        "title_templates": [
            "{subtopic} in Graph Theory",
            "Understanding {subtopic}",
            "{subtopic} for Network Analysis",
            "How {subtopic} Powers Ranking",
            "Graph Algorithms: {subtopic}",
        ],
        "subtopics": [
            "PageRank", "centrality", "directed graphs", "weighted edges",
            "adjacency matrix", "connected components", "topological sort",
            "minimum spanning tree", "community detection", "random walks",
        ],
        "terms": [
            "graph", "node", "edge", "vertex", "directed", "undirected",
            "weight", "path", "cycle", "degree", "centrality",
            "pagerank", "adjacency", "matrix", "component", "cluster",
            "walk", "rank", "damping", "iteration", "convergence",
        ],
        "sentences": [
            "PageRank assigns importance to nodes based on incoming link structure.",
            "A damping factor in PageRank models the probability of following a link.",
            "Centrality measures how important a node is within a graph.",
            "Connected components identify isolated subgraphs within a larger graph.",
            "A directed graph has edges with a source and destination.",
            "Topological sort orders a DAG such that dependencies come first.",
            "A minimum spanning tree connects all nodes with minimum total edge weight.",
            "Random walks on a graph underlie many ranking algorithms.",
            "Community detection groups densely connected nodes together.",
            "The adjacency matrix represents a graph as a 2D array of edge weights.",
        ],
    },
    {
        "name": "systems_programming",
        "title_templates": [
            "{subtopic} in Systems Programming",
            "How {subtopic} Works Under the Hood",
            "{subtopic} for Performance",
            "Understanding {subtopic}",
            "Low-Level {subtopic} Concepts",
        ],
        "subtopics": [
            "memory management", "concurrency", "I/O", "caching",
            "threading", "asyncio", "process isolation",
            "file descriptors", "system calls", "buffers",
        ],
        "terms": [
            "memory", "process", "thread", "async", "io", "file",
            "socket", "buffer", "cache", "lock", "mutex", "semaphore",
            "syscall", "kernel", "heap", "stack", "pointer", "concurrency",
            "coroutine", "event", "loop", "blocking", "nonblocking",
        ],
        "sentences": [
            "AsyncIO allows Python to handle many I/O operations concurrently.",
            "Threads share memory within a process but require careful synchronization.",
            "A mutex ensures only one thread accesses a shared resource at a time.",
            "File descriptors are integer handles to open files or sockets.",
            "The event loop processes tasks one at a time in an async runtime.",
            "Caching frequently accessed data reduces I/O latency.",
            "Memory leaks occur when allocated memory is never freed.",
            "Non-blocking I/O returns immediately and notifies the caller when data is ready.",
            "System calls transition from user space to kernel space for privileged operations.",
            "Coroutines are lightweight cooperative tasks that yield control explicitly.",
        ],
    },
    {
        "name": "nlp",
        "title_templates": [
            "{subtopic} in NLP",
            "How {subtopic} Works",
            "{subtopic}: Text Processing Fundamentals",
            "Applying {subtopic} to Real Text",
            "NLP with {subtopic}",
        ],
        "subtopics": [
            "tokenization", "embeddings", "transformers", "named entity recognition",
            "sentiment analysis", "language modeling", "text classification",
            "attention mechanisms", "word2vec", "BERT",
        ],
        "terms": [
            "token", "word", "sentence", "embedding", "vector",
            "transformer", "attention", "context", "language", "model",
            "bert", "gpt", "nlp", "text", "corpus", "vocabulary",
            "sentiment", "entity", "classification", "generation",
        ],
        "sentences": [
            "Tokenization splits text into words or subwords for processing.",
            "Word embeddings represent words as dense vectors in semantic space.",
            "Transformers use attention to weigh the importance of each word in context.",
            "BERT is a bidirectional transformer pretrained on masked language modeling.",
            "Sentiment analysis classifies text as positive, negative, or neutral.",
            "Named entity recognition identifies people, places, and organizations in text.",
            "Language models assign probabilities to sequences of words.",
            "Attention mechanisms let models focus on relevant parts of the input.",
            "Word2Vec learns embeddings by predicting surrounding words.",
            "Text classification assigns predefined labels to documents.",
        ],
    },
    {
        "name": "python",
        "title_templates": [
            "Python {subtopic} Patterns",
            "How to Use {subtopic} in Python",
            "{subtopic} for Python Developers",
            "Effective {subtopic} in Python",
            "Python {subtopic} Best Practices",
        ],
        "subtopics": [
            "dataclasses", "type hints", "decorators", "generators",
            "context managers", "list comprehensions", "async/await",
            "pathlib", "argparse", "logging",
        ],
        "terms": [
            "python", "function", "class", "module", "package",
            "import", "decorator", "generator", "comprehension",
            "dataclass", "type", "hint", "async", "await", "context",
            "manager", "pathlib", "iterator", "protocol", "abc",
        ],
        "sentences": [
            "Dataclasses reduce boilerplate for classes that primarily store data.",
            "Type hints make function signatures self-documenting and enable static analysis.",
            "Generators produce values lazily, reducing memory usage for large sequences.",
            "Context managers handle resource setup and teardown with the 'with' statement.",
            "Decorators wrap functions to add behavior without modifying their source.",
            "List comprehensions offer a concise way to transform and filter sequences.",
            "async/await syntax makes asynchronous code readable and maintainable.",
            "pathlib provides an object-oriented interface to filesystem paths.",
            "Python's import system allows organizing code into reusable packages.",
            "Abstract base classes define interfaces that subclasses must implement.",
        ],
    },
]


def generate_doc(doc_id: int, topic: dict, rng: random.Random) -> tuple[str, str, str, str]:
    """Returns (title, url, body, snippet)."""
    subtopic = rng.choice(topic["subtopics"])
    title_tmpl = rng.choice(topic["title_templates"])
    title = title_tmpl.format(subtopic=subtopic.title())

    url = f"/docs/{doc_id}"

    n_sentences = rng.randint(3, 6)
    chosen = rng.sample(topic["sentences"], min(n_sentences, len(topic["sentences"])))

    # Inject extra topic terms so TF-IDF has signal to differentiate docs
    extra_terms = rng.sample(topic["terms"], min(5, len(topic["terms"])))
    extra = " ".join(extra_terms) + "."

    body = " ".join(chosen) + " " + extra
    return title, url, body


def generate_edges(num_docs: int, topics: list[dict], docs_per_topic: int, rng: random.Random) -> list[tuple[int, int]]:
    """
    Generate a realistic link graph: documents within the same topic are more
    likely to link to each other (topic cluster links), with a smaller number
    of cross-topic links. This produces meaningful PageRank variation.
    """
    edges: list[tuple[int, int]] = []
    n_topics = len(topics)

    for doc_id in range(num_docs):
        topic_idx = doc_id % n_topics
        topic_start = topic_idx * docs_per_topic
        topic_end = min(topic_start + docs_per_topic, num_docs)

        # 2-4 within-topic links
        n_links = rng.randint(2, 4)
        candidates = [i for i in range(topic_start, topic_end) if i != doc_id]
        for target in rng.sample(candidates, min(n_links, len(candidates))):
            edges.append((doc_id, target))

        # 1 cross-topic link (creates inter-cluster PageRank flow)
        cross_target = rng.randint(0, num_docs - 1)
        if cross_target != doc_id:
            edges.append((doc_id, cross_target))

    return edges


def main(num_docs: int = 10_000, seed: int = 42) -> None:
    rng = random.Random(seed)
    out_dir = Path("data/generated")
    docs_dir = out_dir / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)

    n_topics = len(TOPICS)
    docs_per_topic = num_docs // n_topics

    metadata_rows = []
    for doc_id in range(num_docs):
        topic = TOPICS[doc_id % n_topics]
        title, url, body = generate_doc(doc_id, topic, rng)
        (docs_dir / f"{doc_id}.txt").write_text(body, encoding="utf-8")
        metadata_rows.append({"doc_id": doc_id, "title": title, "url": url})

    with (out_dir / "metadata.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["doc_id", "title", "url"])
        writer.writeheader()
        writer.writerows(metadata_rows)

    edges = generate_edges(num_docs, TOPICS, docs_per_topic, rng)
    with (out_dir / "edges.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["from_doc_id", "to_doc_id"])
        writer.writeheader()
        writer.writerows({"from_doc_id": src, "to_doc_id": dst} for src, dst in edges)

    print(f"Generated {num_docs} docs → {out_dir}/")
    print(f"  docs:     {docs_dir}/")
    print(f"  metadata: {out_dir}/metadata.csv")
    print(f"  edges:    {out_dir}/edges.csv  ({len(edges)} edges)")


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10_000
    main(num_docs=n)
