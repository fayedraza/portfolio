---
key: delta-lake-acid-storage
title: 'Delta Lake: High-Performance ACID Table Storage over Cloud Object Stores'
icon: 🧱
authors:
- Michael Armbrust
- Tathagata Das
- Li Sun
- Burak Yavuz
- Shixiong Zhu
- Mukul Murthy
- Joseph Torres
- Herman van Hovell
- Adrian Ionescu
- Ala Luszczak
- Michal Switakowski
- Maciej Szafranski
- Xiao Li
- Takuya Ueshin
- Mostafa Mokhtar
- Peter Boncz
- Ali Ghodsi
- Sameer Paranjpye
- Pieter Senster
- Reynold Xin
- Matei Zaharia
date: 2020-08
url: https://people.eecs.berkeley.edu/~matei/papers/2020/vldb_delta_lake.pdf
code: https://github.com/delta-io/delta
topics:
- Data Lakes
- Databases
- Distributed Systems
- Storage Systems
---
## Overview

Delta Lake is an open-source storage layer designed to provide ACID transactional guarantees, high-performance metadata operations, and unified batch/streaming semantics directly on top of cloud object storage systems like Amazon S3, Azure Blob Storage, and Google Cloud Storage.

## Why Plain Cloud Object Stores Break Data Pipelines?

- **Object store characteristics:** Cloud stores act as low-cost key-value stores where updating an object requires rewriting the entire file atomically.
- **No multi-object atomicity:** Writing or updating multiple Parquet files across a directory risks exposing partial writes to concurrent readers or corrupting table state if a job fails mid-flight.
- **Eventual consistency:** Even after successful writes, concurrent clients may observe inconsistent subsets of newly written or deleted objects depending on storage engine guarantees.
- **Metadata and listing overhead:** Listing objects across deep partition directories and fetching per-file footer statistics from Parquet/ORC introduces high-latency round trips at petabyte scale.

## Core Storage Format: Data Files + `_delta_log`

- **Immutable Parquet data files:** Each table is a directory containing uniquely named (typically GUID-based) columnar Parquet files. The active file set is tracked strictly by the transaction log rather than expensive directory listings.
- **The `_delta_log` transaction log:** Every commit atomically appends an ordered JSON log entry inside the `_delta_log/` directory, recording discrete actions like `add`, `remove` (tombstones), metadata changes, and `protocol` versions.
- **Periodic Parquet checkpoints:** To keep state reconstruction fast as history grows, Delta Lake compacts non-redundant log actions into native Parquet checkpoint files (every 10 commits by default), which query engines can read in parallel.
- **Protocol evolution and provenance:** The `protocol` action tracks minimum reader and writer versions so new storage format features can roll out safely while preserving backward compatibility.

## ACID Guarantees and Isolation Levels

- **Serializability and snapshot isolation:** Readers reconstruct a consistent snapshot from the latest checkpoint plus subsequent JSON commits, isolating queries from partial or concurrent writes.
- **Upserts, deletes, and merges:** Rather than mutating Parquet files in place, `UPDATE`, `DELETE`, and `MERGE` write new data files and atomically commit `add` and `remove` actions to `_delta_log`.
- **Schema enforcement and evolution:** Metadata actions validate incoming schemas on write to prevent data corruption while supporting explicit, controlled schema evolution over time.

## High-Level Lakehouse Capabilities

- **Time travel and rollbacks:** Because superseded data files remain referenced by older log versions until explicitly removed, users can query historical snapshots reproducible down to a specific commit or timestamp.
- **Physical cleanup (`VACUUM`):** Tombstoned files removed from the active table state remain on object storage to support time travel and in-flight queries until explicitly purged via `VACUUM`.
- **Data layout optimization (`OPTIMIZE` and Z-order):** The `OPTIMIZE` command compacts small files into larger target sizes, while **Z-order clustering** arranges data along a multidimensional space-filling curve across multiple columns to maximize file-level min/max data skipping.
- **Unified batch and streaming I/O:** Streaming jobs can append small micro-batches at low latency (later compacted transactionally) and perform efficient tailing reads against the transaction log, allowing a Delta table to serve simultaneously as an analytical table and a reliable message bus.

## The Lakehouse Paradigm

By layering DBMS-style metadata, ACID transactions, data skipping, and background layout optimization directly onto low-cost cloud object storage, Delta Lake bridges the gap between flexible data lakes and structured data warehouses without locking storage behind a proprietary service.

## Citation

> Michael Armbrust, Tathagata Das, Li Sun, Burak Yavuz, Shixiong Zhu, Mukul Murthy, Joseph Torres, Herman van Hovell, Adrian Ionescu, Ala Luszczak, Michal Switakowski, Maciej Szafranski, Xiao Li, Takuya Ueshin, Mostafa Mokhtar, Peter Boncz, Ali Ghodsi, Sameer Paranjpye, Pieter Senster, Reynold Xin, and Matei Zaharia (2020). *Delta Lake: High-Performance ACID Table Storage over Cloud Object Stores*. Proceedings of the VLDB Endowment (PVLDB), 13(12), 3411–3424. DOI: 10.14778/3415478.3415560.
