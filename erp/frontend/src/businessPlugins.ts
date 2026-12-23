import type { ComponentType } from 'react';
import { Bom } from './Bom';
import { Plan } from './Plan';
import { Mfg } from './Mfg';
import { Route } from './Route';
import { Rfq } from './Rfq';
import { Cost } from './Cost';
import { Boq } from './Boq';
import { Project } from './Project';
import { Quality } from './Quality';
import { Connect } from './Connect';
import { Subcon } from './Subcon';

export const businessPages = new Map<string, ComponentType<{ permissions: string[] }>>([
  ['bom', Bom],
  ['plan', Plan],
  ['mfg', Mfg],
  ['route', Route],
  ['rfq', Rfq],
  ['cost', Cost],
  ['boq', Boq],
  ['project', Project],
  ['quality', Quality],
  ['connect', Connect],
  ['subcon', Subcon],
]);
