# NEXORA-X Dashboard UX & Adaptive Interface Specification

**Status:** Implemented in the dashboard shell on branch `ui/enterprise-adaptive-dashboard-2026`  
**Scope:** Existing browser dashboard presentation and navigation. This document does not claim a completed hardware discovery engine or a certified design system.

## 1. Research basis

The interface combines principles from four public design systems without copying any brand identity:

- **Amazon Cloudscape** — operational application structure, dense data views, predictable side navigation, responsive components, and explicit status communication. <https://cloudscape.design/>
- **NVIDIA Elements** — operational interfaces for AI infrastructure, robotics, and autonomous systems; reusable components and stable UI contracts. <https://nvidia.github.io/elements/>
- **Microsoft Fluent 2** — semantic design tokens, spacing hierarchy, cross-platform consistency, accessibility, and high-contrast support. <https://fluent2.microsoft.design/>
- **Apple Human Interface Guidelines** — adaptive layout, visual hierarchy, and interfaces that respond to available display space. <https://developer.apple.com/design/human-interface-guidelines/>

The product needs an operations interface, not a consumer landing page. The design therefore prioritizes legibility, predictable navigation, status clarity, and safe access to complex workflows.

## 2. Visual system

- Light is the default theme. Dark and System themes are available.
- Neutral surfaces, restrained blue accent, semantic status language, and low-elevation containers keep dense technical data readable.
- Typography and spacing establish hierarchy instead of decorative gradients or oversized cards.
- Tables, JSON output, forms, and technical payloads use compact readable treatments.
- Layout adapts from a persistent desktop navigation rail to a mobile slide-in navigation.
- Reduced-motion preferences are respected.
- Search is keyboard accessible with Ctrl/Cmd+K; Escape closes the mobile navigation.
- Search filters existing module content. It does not submit content to a third-party service.

## 3. Information architecture

| Module | Intended work |
|---|---|
| Command Center | Platform diagnostics and technology-domain catalog |
| Hardware & Devices | Configured device registry, declared capabilities, integrations, physical hardware workflows |
| Security Operations | Defensive baseline, code audit, hardware approval review |
| AI & Agents | Provider setup, AI generation, agent tasks, workflows, schedules |
| Research & Intelligence | Research calculators, knowledge graph, evidence, digital twins, future technology and patent records |
| Platform & Administration | Remaining platform and identity administration tools |

Existing forms and API actions are retained; the redesign reorganizes them rather than silently changing API semantics.

## 4. Hardware-adaptive behavior and trust states

The dashboard must never infer that a device is connected merely because a configuration entry exists.

The new registry calls the existing workspace-scoped `GET /api/v1/hardware/devices` endpoint. That endpoint explicitly returns configured records and states that listing does not probe or connect to physical equipment. Each record is shown with its actual configured domain, driver, enabled flag, and connection field.

The operator can request `GET /api/v1/hardware/devices/{device_id}/capabilities` for driver-declared capability metadata. The UI labels this as **driver-declared capabilities**, not verified live hardware functionality.

Current backend response semantics:
- `configured=true` means a device configuration exists.
- `enabled` reflects the configured enablement flag.
- `connection=not_checked` means no connection check was performed.
- Capability metadata describes what the configured driver declares; it is not evidence that the physical device is present, reachable, correctly identified, or certified.

The UI does not generate arbitrary device controls from a generic JSON response. A safe future control renderer requires a versioned capability schema with typed read/write operations, units, bounds, safety class, permission requirements, evidence provenance, and explicit execution semantics. Unknown capabilities must remain visible as unknown metadata and must not become executable controls.

The adaptive registry is intentionally read-only. Physical writes remain in the existing separate approval workflow.

## 5. Security and privacy

- The existing bearer-token/API authentication flow remains the source of authorization.
- No provider credential or hardware secret is added to frontend source.
- Device data is rendered with DOM text nodes/textContent; returned strings are not interpreted as HTML.
- The new registry does not probe devices, send commands, or request physical writes.
- Existing two-person approval controls remain separate from the read-only registry.
- Theme preference is the only new browser-local preference; no device inventory or API token is stored by this UI layer.

## 6. Performance behavior

- Navigation groups the existing dashboard into pages; inactive pages are hidden rather than continuously animated.
- The new hardware registry loads only when the Hardware & Devices module is opened or manually refreshed.
- Capability metadata is requested only when an operator explicitly inspects a device.
- No continuous polling loop is introduced.
- The implementation does not add a charting framework or large UI dependency.

## 7. Validation and known limits

This change updates the dashboard HTML and JavaScript only; it does not alter backend routes, identity policy, device drivers, or hardware execution logic.

The repository's implementation status states that API regression coverage exists but a separate browser-driven dashboard acceptance suite is not currently part of CI. Therefore this UI change must not be described as browser-tested or production-certified until it passes browser acceptance on supported desktop and mobile sizes.

Still required for a full universal hardware-adaptive product:
1. A versioned, evidence-bearing capability schema shared by every adapter.
2. Explicit evidence records for identity confidence, detection source, timestamp, and verification status.
3. Schema-driven UI controls with unit/range validation, role checks, approval gates, and audit linkage.
4. Browser automation for keyboard navigation, responsive breakpoints, theme modes, authentication, error states, and API-backed hardware fixtures.
5. Hardware-in-the-loop qualification for every supported device/driver profile.

The current dashboard can display existing platform workflows and configured hardware records. It cannot, by itself, discover every possible future hardware category or certify every vendor device.
