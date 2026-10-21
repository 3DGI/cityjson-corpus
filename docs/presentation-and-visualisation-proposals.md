# Presenting cityjson-corpus: five interface proposals

Design report · 19 October 2026 · Repository baseline: `8d60e38`, with the local workspace inspected on this date.

**Recommendation:** make a searchable case library the centre of the experience, give newcomers a short task-based entrance, and add concept, comparison, and dataset views over the same cases. Every route should lead to one consistent case page explaining **what this case demonstrates, what software should do, and how to obtain the exact input**.

These proposals assume ideal rendering, search, distribution, and inspection tools. They evaluate the organisation and interaction, without restricting the design to the current documentation framework. The mockups are schematic proposals, not screenshots of an implemented product. Their case names refer to existing cases; any proposed curation or interface state is identified below.

[Open the six mockups as a visual gallery](mockups/corpus-presentation/index.html), or read them alongside the proposals below.

## 1. What the interface needs to explain

The corpus is both a collection of examples and a contract for testing software. Its most useful unit is a **case**: a purpose, an expected behaviour, and pointers to input data. A downloadable file alone cannot communicate that contract.

The inspected source tree and catalog agree on **53 cases**:

| Purpose | Cases | Plain-language entry point |
| --- | ---: | --- |
| Conformance | 35 | Handle valid CityJSON |
| Invalid | 4 | Reject broken inputs |
| Operation | 2 | Preserve data during operations |
| Workload | 12 | Measure performance |

There are 39 checked-in, 8 generated, and 6 acquired cases. These are acquisition methods, not quality grades. The first three purpose groups form the correctness corpus. Source kind, representation, and artifact role are separate dimensions. This follows the current [vocabulary](https://github.com/3DGI/cityjson-corpus/blob/8d60e38d1c11278a1689bb8162cd9199978e06b0/schemas/README.md) and [correctness design decision](adr/0010-correctness-corpus-coverage-and-generated-cases.md).

The current [documentation generator](https://github.com/3DGI/cityjson-corpus/blob/8d60e38d1c11278a1689bb8162cd9199978e06b0/scripts/generate_docs.py) presents descriptions, metadata lists, paths, and source JSON. The opportunity is to make relationships and useful choices visible before asking readers to interpret those fields.

### A shared mental model

```text
User task or CityJSON concept
             |
             v
           CASE  ------> EXPECTATIONS
             |           accept / reject / preserve
             v
         ARTIFACT(S) ---> PROVENANCE
             |           source / recipe / derivation / license
             v
        EXACT INPUT ---> optional external test or benchmark run
                         observed results, tied to that input
```

One case can refer to several artifacts, and a physical artifact may serve several cases. A dataset view groups related cases without merging their identities. A corpus revision, upstream dataset version, CityJSON version, and tool version must remain distinguishable.

Two readers may need the same case for different reasons. A parser developer might find `ops_3dbag` through hierarchy preservation; a GIS developer might find it through the 3DBAG dataset. Both should arrive at the same case page.

### The four most important questions

| Reader | Question | Successful outcome |
| --- | --- | --- |
| Tool implementer | “Which inputs exercise the behaviour I am implementing?” | A small, relevant selection with explicit expectations |
| Performance engineer | “What changes between these workloads?” | Comparable inputs with differences and provenance explained |
| Learner or domain expert | “How is this CityJSON concept represented?” | A minimal example connected to a diagram and its JSON |
| Maintainer | “What is represented, missing, or difficult to reuse?” | Traceable coverage, acquisition state, and release differences |

## 2. Proposal A — A case library organised around tasks

**Best general-purpose front door.** Present a searchable, filterable table of cases, with a readable detail panel. Above it, offer “Handle valid data”, “Reject broken inputs”, “Preserve data”, and “Measure performance”. Each is a saved view with visible filters, so the user can broaden the selection.

![Case library mockup: task filters, case table, and a case explanation panel.](mockups/corpus-presentation/01-case-library.svg)

**Example journey:** select “Preserve data”, search for hierarchy, open “Compact 3DBAG operations”, read its six preservation expectations, and choose the canonical input. Add another case to a selection for later export.

Show a friendly title and stable ID together. Search should accept IDs, descriptive phrases, assertion names, and familiar aliases such as “JSONL” and “CityJSON sequence”. Start with purpose, concept, data origin, and layout filters; put technical fields in “More filters”. Define concept tags through reviewed metadata rather than guessing solely from identifiers.

Keep the result table compact: case, purpose, layout, expected behaviour, and how to get it. Source kind and size can be optional columns. Preserve the query, filters, sort order, and selected revision in a shareable URL. After a zero-result query, explain which filters constrain the result and offer individual resets.

Use a persistent selection tray to compare or export cases. Export should include case IDs, expectations, artifact references, and a pinned revision; a future release service can also supply immutable artifact hashes and download locations. Allow browsing and selection without an account.

**Why it works:** it supports both known-item lookup and exploratory selection, and gives all four corpus layers equal visibility. It also scales from the current 53 cases without requiring a more complicated mental model.

**Tradeoff:** a table cannot teach CityJSON by itself. Give unfamiliar concepts short explanations and links into Proposal B. Avoid putting all metadata columns into the default view.

## 3. Proposal B — A concept atlas with linked examples

**Best for learning and understanding coverage.** Organise the entrance around concepts: objects and hierarchy, coordinates and transforms, geometry and boundaries, semantics, appearance, extensions, and feature streaming. These correspond to topics in the [CityJSON 2.0.2 specification](https://www.cityjson.org/specs/2.0.2/). The corpus records its format target as `2.0`; a future topic mapping should additionally identify the specification revision it references.

![Concept atlas mockup: a topic navigator linked to a boundary diagram, JSON excerpt, and an expected rejection.](mockups/corpus-presentation/02-concept-atlas.svg)

**Example journey:** choose “Geometry → Vertex references”, inspect the out-of-range index example, and follow the highlighted `99` from the boundary array to the missing vertex. The case explains that rejection is expected. The raw input remains available, including any other defects it may contain.

The central view has three linked parts: a short explanation, the relevant JSON, and a visual representation. Selecting a JSON member highlights its object, surface, vertex, or relationship. Selecting a surface reveals its boundary indices and semantic assignment. Every annotation should link to a stable JSON pointer where applicable.

Choose the visual form to match the concept:

| Concept | Useful visual | Interaction that teaches something |
| --- | --- | --- |
| Object hierarchy | Expandable tree; graph when relationships require it | Follow parents and children, preserving object identity |
| Boundary nesting | Nested shell/surface/ring diagram | Expand one level and highlight the corresponding indices |
| Vertex references | Index table plus small geometry sketch | Trace a boundary entry to a vertex; label unresolved references |
| Coordinates | Stored and transformed coordinate values | Show scale and translation for one selected vertex |
| Semantics and appearance | Labelled surface view and assignment table | Trace a surface to its semantics, material, or texture |
| Feature sequences | Header followed by individual feature records | Step through records and show the scope of each root ID |
| Attributes | Keys, value types, nulls, and nested structure | Compare the same key across objects |

A second view shows a **coverage matrix**: topics against valid examples, rejection examples, and operation cases. Cells link to evidence and use explicit states such as “Mapped cases”, “No case mapped”, and “Mapping not reviewed”. A case count is not a completeness score. An omnibus case claiming broad coverage must not automatically fill every cell.

**Why it works:** it reveals what is hard to learn from filenames or a rendered city alone. It can also expose gaps to contributors.

**Tradeoff:** reliable topic and specification mappings need editorial work. An empty cell may mean missing annotation rather than missing coverage. Show the mapping status and reviewer context; do not label it a conformance result.

## 4. Proposal C — A comparison workbench

**Best for performance work and precise input selection.** Let users place two to four cases side by side, align their characteristics, and highlight what changes. Offer “Same dataset, different layouts” and “Similar shape, different attribute types” as curated starting points.

![Comparison workbench mockup: two attribute workloads with shared profile settings and explicit differences.](mockups/corpus-presentation/03-comparison-workbench.svg)

**Example journey:** compare `stress_attribute_heavy_homogenous` and `stress_attribute_heavy_heterogenous`. Both profiles request 1,000 Building objects and 60 flat attributes per object. Explain the different typing rules, seeds, and null generation policies. These are related workloads, but their differing seeds mean they are not an exactly controlled one-variable experiment.

Separate three kinds of information visually:

- **Requested shape:** values from a generator profile, including ranges, enabled features, seed, and intended workload emphasis.
- **Measured artifact:** actual byte size, object counts, vertex counts, and distributions, with the artifact digest and summary provenance.
- **Observed run:** optional measurements from a consuming tool, including its version, operation, machine, repetitions, and measurement method.

Use aligned numbers, difference highlighting, and small horizontal bars with explicit units. For an overview of many artifacts, offer a scatterplot of file size against CityObject count, coloured and labelled by layout. Mark derived previews or samples. Use log axes only when justified by the range and visibly label them.

A comparison should explain its limits before offering a performance interpretation. For example, a four-tile 3DBAG cluster changes the spatial selection and scale; it is not another encoding of the single-tile input. Matching object counts alone do not prove semantic equivalence. Differences in coordinate precision, feature packaging, and vertex duplication may matter.

**Why it works:** it helps readers understand the intended workload and avoid attributing a difference to the wrong variable.

**Tradeoff:** a workbench is more demanding for newcomers. Keep it one action away from the library, and let users start with a curated pair. Benchmark charts should appear only when actual run records exist. The corpus supplies inputs and expectations; external harnesses can remain responsible for execution, consistent with [ADR 0009](adr/0009-cityjson-benchmark-corpus-design.md).

## 5. Proposal D — A dataset atlas with spatial and provenance views

**Best for people who recognise datasets and places before test-case names.** Start with source collections such as 3DBAG and Basisvoorziening 3D, alongside a synthetic collection. A real-data collection page combines a spatial overview, version and selection information, a layout table, and a small derivation diagram.

![Dataset atlas mockup: a schematic spatial selection and a provenance diagram linking the raw tile, layout derivatives, and compact operation subset.](mockups/corpus-presentation/04-dataset-atlas.svg)

**Example journey:** open 3DBAG, inspect the pinned tile, switch between its single-file, sequence, and feature-file views, then follow “Compact operation example” to `ops_3dbag`.

The map should show the footprint or extent of the selected artifact and offer an object-level 3D preview on demand. Show its coordinate reference system, extent source, and whether the display uses a sample. Synthetic fixtures without a meaningful location belong in a local coordinate preview or structural view. An unavailable CRS should produce an explicit “Location unavailable” state rather than a guessed location.

The provenance view is equally important. For the inspected 3DBAG acquisitions, show the raw CityJSON tile leading to the exported sequence and split feature-file layout, and separately to the compact operation subset. Display producer and derivation on the connections. Mark the JSONL and feature-file outputs as **benchmark-only**, and explain that this describes their role as test inputs. It is not a verdict on their quality.

Keep the merged cluster as a separate spatial selection. Show its contributing tiles rather than implying it derives from the single tile alone.

The local acquisition manifest provides a useful concrete demonstration: the raw tile has 949 root features and 1,898 CityObjects; the compact operation fixture has one root feature, two CityObjects, and 16 vertices. The labels must distinguish features from objects. These are locally observed artifact summaries, not universal dataset statistics or claims about a published corpus release.

**Why it works:** it makes source identity, scope, layout alternatives, and derivation understandable together.

**Tradeoff:** geography explains only part of this corpus. Most current cases are synthetic fixtures, and several important failures are structural. This is a valuable dataset view, with lower priority as the universal landing page.

## 6. Proposal E — Guided paths with a selection builder

**Best for first use.** Begin with a small set of goals and provide a short, editable route through relevant cases. Example paths are “Build a reader”, “Check a converter”, “Understand CityJSON”, and “Choose performance inputs”.

![Guided path mockup: a reader-testing journey with explanations and a reusable case selection.](mockups/corpus-presentation/05-guided-paths.svg)

**Example journey:** choose “Build a reader”, start with the minimal valid fixture, inspect the missing-type rejection case, then examine hierarchy and streaming examples. Each step explains why that case is included and which expectation the consuming test must check. Finish with a pinned selection and integration guidance.

Use a transparent recommendation rule: “Included because it exercises feature root-ID scope.” Let users remove steps, add cases from the library, and skip directly to the complete selection. A recommended path is a starting set, not proof of complete parser or validator coverage.

Ask only questions that change the recommendation: the operation being implemented, desired layouts, and whether the user wants a compact starter set or broader coverage. Accounts, setup commands, and tool-specific configuration should not precede discovery.

**Why it works:** it removes the need to learn the corpus taxonomy before doing useful work.

**Tradeoff:** maintainers must curate the routes and avoid overstating their completeness. Experienced users need a prominent “Browse all cases” escape route and stable links directly to cases.

## 7. One case page shared by all five proposals

![Shared case page mockup: purpose and expected checks above linked geometry and structure views, followed by artifact provenance and acquisition.](mockups/corpus-presentation/06-shared-case-page.svg)

The case page is the highest-value common component. Arrange it in this order:

1. **Purpose:** friendly title, stable ID, one-sentence explanation, corpus revision, and CityJSON version.
2. **Expected behaviour:** acceptance or rejection plus preservation checks in plain language. Keep check IDs available for integration.
3. **Understand the input:** select Structure, Geometry, Attributes, or Source. Choose the initial tab according to the case: structure for hierarchy, indexed boundaries for invalid references, and a small scene for real geometry.
4. **Get this input:** explicit artifact choice, role, size when known, license/attribution, provenance, and an appropriate download or preparation action.
5. **Related cases:** explain the relationship, such as “same source, another layout” or “same concept, expected rejection”.

For `ops_3dbag`, opening a hierarchy node should highlight the matching object in the scene and the source JSON. Selecting a semantic surface should reveal its boundary-to-semantics mapping. A mobile view should show one inspector at a time while retaining the selection. Every visual should also have a readable table or textual representation.

Expected checks are not checkboxes that become green when a file is opened. The current invariant schema stores check IDs and descriptions; it does not supply executable predicates. Show **“Expected: preserve hierarchy”**, with **“No run attached”** when applicable. An optional external result can show pass or fail only with a named runner, version, input identity, and execution context.

Deliberately invalid cases need a diagnostic inspector that can display their original bytes and unresolved references. Do not silently repair them to make a scene render. A viewer failing to render is not evidence that a validator correctly rejected the intended defect.

## 8. Which approach should lead?

These assessments are design judgements to test with users, not measured usability results.

| Proposal | Strongest use | Main difficulty | Recommended position |
| --- | --- | --- | --- |
| A. Case library | Find, select, and reuse cases | Requires help with unfamiliar terms | Main workspace |
| B. Concept atlas | Learn the format; inspect coverage evidence | Requires reviewed topic mappings | Learn and coverage views |
| C. Comparison workbench | Understand workload differences | Requires careful comparison context | Compare action and dedicated view |
| D. Dataset atlas | Explore real sources, places, and layouts | Geography does not describe every case | Dataset view |
| E. Guided paths | Choose a useful first selection | Curated paths can imply too much coverage | Compact welcome page |

The recommended combined navigation is:

```text
cityjson-corpus                     Search cases and concepts

Start here   Cases   Concepts   Compare   Datasets   About
     |         |        |          |         |
  guided       +--------+----------+---------+
  choices               |
                   shared case page
                        |
             selection / exact input / expectations
```

The welcome page should take only one screen: a short explanation, four task choices, search, and “Browse all cases”. Frequent visitors can link directly to the library. Keep contribution guidance, schema reference, and architecture notes under About and relevant contextual links.

For a primarily educational audience, make B the landing experience. For a predominantly performance-engineering audience, make C the default workspace. For a corpus that later becomes dominated by geographically diverse real datasets, D could take precedence. The current mixture favours A with E as its introduction.

## 9. Data and interaction rules needed to make it trustworthy

### Use existing facts; identify additional metadata

| Interface information | Available now | Additional work for the proposed experience |
| --- | --- | --- |
| Case identity, purpose, origin, layout | `case.json` and derived catalog | Friendly titles and search aliases |
| Expected acceptance and preservation | `invariants.json` IDs and descriptions | Structured concept links; optional runner integration |
| Artifact derivation and role | Acquisition output descriptors | Consistent cross-case relationship view |
| Counts, extents, types, size, checksum | Local acquired artifact manifests | Revision-bound published summaries and equivalent coverage for other artifacts |
| Requested synthetic shape | Generator profiles | Comparable presentation of settings and actual measurements |
| Specification coverage | Descriptions and assertions provide starting evidence | Reviewed, revision-specific topic-to-case mappings |
| Acquisition and reuse | Artifact paths, recipes, acquisition metadata | Clear artifact-level availability and actionable release locations |
| Reproducible selections | Stable IDs and repository revisions | Selection export format; release and checksum integration |
| Execution results | No shared run-result contract identified | Optional external result format with full context |

The [Geodepot distribution proposal](geodepot-corpus-distribution-plan.md) is a possible future delivery mechanism. Present it as planned work. Its intended release pinning can support “Get this selection”, but the interface design should depend on stable artifact identity rather than a particular distribution tool.

### Keep status dimensions separate

| Dimension | Example labels | Meaning |
| --- | --- | --- |
| Expected outcome | Accept; reject; preserve listed properties | What consuming software should do |
| Input role | Canonical; benchmark-only | How the artifact may be used as a reference |
| Availability | In repository; download available; preparation required; unavailable | What the visitor can obtain in this context |
| Evidence | Summary recorded; checksum verified; no run attached | Which observations exist and what they establish |

“Published” in acquisition metadata means the upstream source exists; it does not automatically mean that every derived corpus layout has a hosted download. “Generated” describes origin and does not tell users whether a prebuilt artifact is available. A public browser also cannot claim that an input exists on the visitor’s computer.

Keep unknown sizes and counts as “Not measured”, never zero. Show conflicting or stale summaries with their revision and artifact identity. Missing metadata should leave the rest of a case usable. A failed preview should retain the source and expectations.

### Make the visual language consistent

Use purpose labels for case categories, neutral labels for artifact origin, and explicit text for expected rejection. Reserve observed pass/fail styling for actual runs. Colour must have accompanying labels or symbols, following [W3C guidance on use of colour](https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html).

Provide keyboard navigation, visible focus, meaningful headings, persistent selection when changing views, and tabular equivalents to plots. Prefer expandable trees and small local relationship diagrams to a large graph of the entire corpus. Preview large inputs progressively, state sample limits, and let users request the full inspection explicitly. These are interaction principles, even when ideal tools make rendering cheap.

## 10. How to evaluate the proposals

Use the same tasks with each candidate entrance, covering both new and experienced users:

| Task | What to observe |
| --- | --- |
| Find a deliberately invalid reference case and explain its expectation | Whether the user distinguishes expected rejection from an observed failure |
| Find a compact real-geometry hierarchy fixture | Whether they reach `ops_3dbag` without downloading the workload tile |
| Compare 3DBAG single-file and sequence inputs | Whether they notice derivation, artifact role, and selection scope |
| Explain homogeneous versus heterogeneous attributes | Whether they distinguish profile settings from measured outcomes |
| Share a small reproducible case selection | Whether the selection identifies cases, revision, and exact inputs when available |

Measure successful completion, wrong choices, time to first useful case, and confidence in explaining the choice. Also ask users to interpret a coverage cell, a benchmark-only label, and an absent preview. A fast click path is not sufficient if those concepts are misunderstood.

Build the experience in independently useful stages: first the library and shared case page; then guided selections and curated concept links; then comparison and dataset views. Add coverage claims, release comparisons, or external run charts only when their supporting metadata is dependable. This ordering prioritises user value rather than framework limitations.

## Evidence and scope

Repository observations come from the [case tree](https://github.com/3DGI/cityjson-corpus/blob/8d60e38d1c11278a1689bb8162cd9199978e06b0/cases/README.md), [catalog](https://github.com/3DGI/cityjson-corpus/blob/8d60e38d1c11278a1689bb8162cd9199978e06b0/catalog/cases.json), [case schema](https://github.com/3DGI/cityjson-corpus/blob/8d60e38d1c11278a1689bb8162cd9199978e06b0/schemas/case.schema.json), [invariant schema](https://github.com/3DGI/cityjson-corpus/blob/8d60e38d1c11278a1689bb8162cd9199978e06b0/schemas/invariants.schema.json), [artifact contract](https://github.com/3DGI/cityjson-corpus/blob/8d60e38d1c11278a1689bb8162cd9199978e06b0/artifacts/README.md), [documentation generator](https://github.com/3DGI/cityjson-corpus/blob/8d60e38d1c11278a1689bb8162cd9199978e06b0/scripts/generate_docs.py), and the two architecture decisions referenced above. The count of 53 was checked independently against source case files.

The attribute comparison uses the existing [homogeneous profile](https://github.com/3DGI/cityjson-corpus/blob/8d60e38d1c11278a1689bb8162cd9199978e06b0/cases/workloads/stress_attribute_heavy_homogenous/profile.json) and [heterogeneous profile](https://github.com/3DGI/cityjson-corpus/blob/8d60e38d1c11278a1689bb8162cd9199978e06b0/cases/workloads/stress_attribute_heavy_heterogenous/profile.json). The rejection example uses the existing [out-of-range vertex fixture](https://github.com/3DGI/cityjson-corpus/blob/8d60e38d1c11278a1689bb8162cd9199978e06b0/cases/invalid/invalid_out_of_range_vertex_index/invalid_out_of_range_vertex_index.json). The compact operation example uses its [case](https://github.com/3DGI/cityjson-corpus/blob/8d60e38d1c11278a1689bb8162cd9199978e06b0/cases/operations/ops_3dbag/case.json) and [expectations](https://github.com/3DGI/cityjson-corpus/blob/8d60e38d1c11278a1689bb8162cd9199978e06b0/cases/operations/ops_3dbag/invariants.json).

Numerical 3DBAG summaries were read from the ignored local file `artifacts/acquired/3dbag/v20250903/manifest.json`; they are recorded here as dated observations because that file is not part of every checkout. The drawings are conceptual illustrations, not renderings of those geometries. The proposals do not claim that the current corpus has complete specification coverage, published immutable snapshots, or a hosted benchmark-results service.
