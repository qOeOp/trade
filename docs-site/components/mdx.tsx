import { Step, Steps } from 'fumadocs-ui/components/steps';
import defaultMdxComponents from 'fumadocs-ui/mdx';
import type { MDXComponents } from 'mdx/types';
import { EvidenceGates, LedgerTables, PrecheckLoop, ResearchLoop, ServiceAccess } from './mdx/figures';
import { Ref } from './mdx/ref';
import { ArchitectureOverview } from './mdx/architecture-overview';

export function getMDXComponents(components?: MDXComponents) {
  return {
    ...defaultMdxComponents,
    ArchitectureOverview,
    EvidenceGates,
    LedgerTables,
    PrecheckLoop,
    Ref,
    ResearchLoop,
    ServiceAccess,
    Step,
    Steps,
    ...components,
  } satisfies MDXComponents;
}

declare global {
  type MDXProvidedComponents = ReturnType<typeof getMDXComponents>;
}
