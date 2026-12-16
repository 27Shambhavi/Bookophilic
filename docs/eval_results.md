# Bookophilic RAG Evaluation Results

- **Run Date:** 2026-12-16 11:51 UTC
- **Mode:** Offline Fixture (MiniLM 384-dim + Mock LLM/Web)
- **Dataset Size:** 27 questions (11 in-library, 8 multi-book comparison, 8 out-of-library)

## Summary Comparison

| Metric | Classic RAG | Agentic RAG |
| --- | ---: | ---: |
| Correct / Expected Answer (27 total) | 0/27 (0%) | 23/27 (85%) |
| Groundedness (27 total) | 13/27 (48%) | 26/27 (96%) |
| Correct 'Not Found' Abstention (8 out-of-library) | 0/8 (0%) | 8/8 (100%) |

## Per-Question Breakdown

| ID | Category | Question | Classic (Acc / Grd) | Agentic (Acc / Grd / Fallback) |
| --- | --- | --- | --- | --- |
| in_01 | in_library | What are the four laws of behavior change in Atomic Habits? | FAIL / PASS | PASS / PASS / False |
| in_02 | in_library | What does Atomic Habits say about 1% daily improvements? | FAIL / PASS | PASS / PASS / False |
| in_03 | in_library | What is habit stacking according to my notes? | FAIL / FAIL | PASS / PASS / False |
| in_04 | in_library | What does Marcus Aurelius write in Meditations about power over the mind? | FAIL / FAIL | PASS / PASS / False |
| in_05 | in_library | According to Meditations, how should obstacles be viewed? | FAIL / PASS | FAIL / PASS / False |
| in_06 | in_library | What does Cal Newport define as Deep Work? | FAIL / PASS | PASS / PASS / False |
| in_07 | in_library | What is attention residue in Deep Work? | FAIL / PASS | PASS / PASS / False |
| in_08 | in_library | What scheduling strategies are discussed in my Deep Work notes? | FAIL / PASS | PASS / PASS / False |
| in_09 | in_library | How does Nick Bostrom define superintelligence? | FAIL / PASS | PASS / PASS / False |
| in_10 | in_library | What is the control problem in Superintelligence? | FAIL / FAIL | PASS / PASS / False |
| in_11 | in_library | What is an intelligence explosion? | FAIL / PASS | PASS / PASS / False |
| cmp_01 | multi_book_comparison | Compare how Atomic Habits and Deep Work treat environment and distractions. | FAIL / PASS | PASS / PASS / False |
| cmp_02 | multi_book_comparison | Compare Stoic control in Meditations with behavior cues in Atomic Habits. | FAIL / PASS | FAIL / PASS / False |
| cmp_03 | multi_book_comparison | Compare Deep Work's cognitive focus with Meditations' mental discipline. | FAIL / PASS | FAIL / PASS / False |
| cmp_04 | multi_book_comparison | Compare compounding effects in Atomic Habits and recursive self-improvement in Superintelligence. | FAIL / PASS | PASS / PASS / False |
| cmp_05 | multi_book_comparison | How do Meditations and Superintelligence differ in their view of human agency and control? | FAIL / PASS | PASS / PASS / False |
| cmp_06 | multi_book_comparison | Compare deliberate practice routines in Deep Work with habit stacking in Atomic Habits. | FAIL / FAIL | PASS / PASS / False |
| cmp_07 | multi_book_comparison | Contrast the risks of attention residue in Deep Work with existential alignment risks in Superintelligence. | FAIL / FAIL | PASS / FAIL / False |
| cmp_08 | multi_book_comparison | What lessons on daily consistency emerge when combining Atomic Habits and Meditations? | FAIL / FAIL | FAIL / PASS / False |
| out_01 | out_of_library | Who is the author of Dune and what are the sandworms called? | FAIL / FAIL | PASS / PASS / True |
| out_02 | out_of_library | What happens to Bilbo Baggins when he meets Smaug in The Hobbit? | FAIL / FAIL | PASS / PASS / True |
| out_03 | out_of_library | How does Stephen Hawking explain Hawking radiation in A Brief History of Time? | FAIL / FAIL | PASS / PASS / True |
| out_04 | out_of_library | What are the two thinking systems in Daniel Kahneman's Thinking, Fast and Slow? | FAIL / FAIL | PASS / PASS / True |
| out_05 | out_of_library | Explain Yuval Noah Harari's Cognitive Revolution from Sapiens. | FAIL / FAIL | PASS / PASS / True |
| out_06 | out_of_library | What value investing margin-of-safety rule does Benjamin Graham teach? | FAIL / FAIL | PASS / PASS / True |
| out_07 | out_of_library | Who won the Nobel Prize in Literature in 2024? | FAIL / FAIL | PASS / PASS / True |
| out_08 | out_of_library | What are the core principles of clean architecture in Robert Martin's Clean Code? | FAIL / FAIL | PASS / PASS / True |
