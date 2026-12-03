# Milestone 7 — AI Knowledge Assistant (teaching notes)

## What Ontology concept is being implemented?

**Grounded question answering over a Knowledge Graph.**

The assistant does not “know” automotive facts by itself. It:

1. Maps the question to a SPARQL pattern
2. Reads answers from Oxigraph
3. Optionally asks Ollama only to rephrase those rows

## Why is it required?

Business users ask in English (“which cases lack certificates?”). SPARQL is precise but technical. A grounded assistant gives a friendly answer while staying faithful to graph facts.

## How does the Python code work?

`ai_assistant.py`:

- Detects intent with simple keyword rules (learning-friendly, no LangChain)
- Runs a fixed SPARQL query for that intent
- Builds a deterministic answer from the rows
- If Ollama is up, rephrases with a strict prompt: *use only these JSON facts*
- Always shows entities, relationships, result rows, and the SPARQL used

If Ollama is down, the rest of OpenOntology keeps working.

## What happens to the RDF triples?

They are only read. No new instance triples are invented by the LLM.

## How does this relate to Graph.Build?

After the graph is published, users want natural-language exploration. Enterprise tools often add a grounded chat / QA layer on top of SPARQL or graph APIs. Milestone 7 is a minimal version of that idea.

## How would this look in an enterprise environment?

- Retrieval constrained to authorised named graphs
- Audit logs of question → SPARQL → answer
- Human review for high-risk domains
- Evaluation sets to catch hallucination regressions
- Stronger NL→SPARQL models with schema validation before execution

## Try this yourself

1. Ensure Graph Builder has loaded `vehicles_batteries_csv`.
2. Ask: “Which vehicles have batteries approaching end of life?”
3. Ask: “Which recycler is assigned to case EOL-2024-001?”
4. Ask: “Which cases have not received certificates?”
5. Ask: “Show the journey of battery BAT-UK-1001 from vehicle to recycler”
6. Confirm the evidence tables match the answer.
