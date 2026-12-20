import type React from 'react';
import { Briefcase, HeartHandshake, Moon, Palette, Wand2, Zap } from 'lucide-react';
import type { CharacterArchetype } from '../../types/studio';

export interface ArchetypeDescriptor {
  id: CharacterArchetype;
  label: string;
  flowTitle: string;
  subtitle: string;
  flowDescription: string;
  sampleName: string;
  samplePrompt: string;
  icon: React.ElementType;
  badgeColor: string;
  cardAccent: string;
}

export const CHARACTER_ARCHETYPES: ArchetypeDescriptor[] = [
  {
    id: 'The Eccentric',
    label: 'The Eccentric',
    flowTitle: 'Le personnage excentrique',
    subtitle: 'Exubérant & créatif décalé',
    flowDescription:
      'Des personnages atypiques et inoubliables. Magnétiques, ils ont un charme singulier.',
    sampleName: 'Sora',
    samplePrompt:
      'Creative eccentric inventor with sculpted copper hair, round brass goggles, structured pastel coat, editorial studio lighting',
    icon: Palette,
    badgeColor: 'bg-fuchsia-500/10 text-fuchsia-400 border-fuchsia-500/30',
    cardAccent: 'from-fuchsia-500/20 via-pink-500/10 to-surface-raised',
  },
  {
    id: 'The Professional',
    label: 'The Professional',
    flowTitle: 'Le personnage professionnel',
    subtitle: 'Corporate & formel',
    flowDescription: 'Soigné, éloquent, compétent et toujours maître de sa présence à l’écran.',
    sampleName: 'Camille',
    samplePrompt:
      'Composed executive chef and strategist in crisp tailored white jacket, clean natural studio portrait, subtle depth of field',
    icon: Briefcase,
    badgeColor: 'bg-blue-500/10 text-blue-400 border-blue-500/30',
    cardAccent: 'from-blue-500/20 via-sky-500/10 to-surface-raised',
  },
  {
    id: 'The Wildcard',
    label: 'The Wildcard',
    flowTitle: 'Le personnage aléatoire',
    subtitle: 'Spontané & imprévisible',
    flowDescription: "En dehors de l'humain ou du conventionnel, tout peut devenir un personnage.",
    sampleName: 'Nova',
    samplePrompt:
      'Iridescent geometric cyber-automaton with faceted violet crystal visor and woven bronze collar, cinematic rim light',
    icon: Zap,
    badgeColor: 'bg-amber-500/10 text-amber-400 border-amber-500/30',
    cardAccent: 'from-amber-500/20 via-purple-500/10 to-surface-raised',
  },
  {
    id: 'The Familiar',
    label: 'The Familiar',
    flowTitle: 'Le personnage principal',
    subtitle: 'Accessible & chaleureux',
    flowDescription: "Authentiques et ancrés dans la réalité, tout le monde peut s'y identifier.",
    sampleName: 'Léo',
    samplePrompt:
      'Warm everyday protagonist in weathered olive canvas jacket, expressive eyes, natural overcast daylight cinema look',
    icon: HeartHandshake,
    badgeColor: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30',
    cardAccent: 'from-emerald-500/20 via-teal-500/10 to-surface-raised',
  },
  {
    id: 'The Wicked',
    label: 'The Wicked',
    flowTitle: 'Le personnage malfaisant',
    subtitle: 'Sombre, énigmatique & intense',
    flowDescription: 'Antagonistes puissants et charismatiques qui dominent chaque scène.',
    sampleName: 'Vesper',
    samplePrompt:
      'Split-toned black-and-silver bob hair, sharp high-collar obsidian coat, calm piercing gaze, dramatic chiaroscuro',
    icon: Moon,
    badgeColor: 'bg-rose-500/10 text-rose-400 border-rose-500/30',
    cardAccent: 'from-rose-500/20 via-red-500/10 to-surface-raised',
  },
  {
    id: 'The Fantastical',
    label: 'The Fantastical',
    flowTitle: 'Le personnage fantastique',
    subtitle: 'Mythique, féérique & onirique',
    flowDescription: 'Êtres éthérés et oniriques à la croisée de l’humain et du mythique.',
    sampleName: 'Lyra',
    samplePrompt:
      'Ethereal silver-haired oracle with frosted filigree collar, translucent pearl shimmer skin, soft mist lighting',
    icon: Wand2,
    badgeColor: 'bg-purple-500/10 text-purple-400 border-purple-500/30',
    cardAccent: 'from-purple-500/20 via-indigo-500/10 to-surface-raised',
  },
];

export const VOICE_STYLE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: 'feminine_soft', label: 'Voix Douce (Féminine)' },
  { value: 'feminine_dramatic', label: 'Voix Expressive (Féminine)' },
  { value: 'feminine_mature', label: 'Voix Posée (Féminine)' },
  { value: 'whisper_intimate', label: 'Chuchotée / Intime' },
  { value: 'masculine_deep', label: 'Voix Grave (Masculine)' },
  { value: 'masculine_scholar', label: 'Voix Analytique / Docteur (Masculine)' },
  { value: 'masculine_charismatic', label: 'Voix Charismatique (Masculine)' },
  { value: 'masculine_aristocrat', label: 'Voix Aristocrate / Posée (Masculine)' },
  { value: 'warm_narrator', label: 'Narrateur Chaleureux' },
  { value: 'energetic_youth', label: 'Dynamique / Jeune' },
  { value: 'robotic_fx', label: 'Synthétique / IA' },
];

export function isSafeMediaUrl(url: string): boolean {
  const trimmed = url.trim();
  if (!trimmed) return false;
  if (/^(javascript|vbscript):/i.test(trimmed)) return false;
  if (/^data:/i.test(trimmed)) {
    return /^data:(image|video|audio)\//i.test(trimmed);
  }
  return /^(https?:\/\/|\/\/|blob:|\/)/i.test(trimmed);
}

export function resolveCharacterSheetSrc(referenceImagePath?: string | null): string | null {
  const trimmed = referenceImagePath?.trim();
  if (!trimmed) return null;
  if (/^(https?:\/\/|\/api\/|blob:|data:image\/)/i.test(trimmed) && isSafeMediaUrl(trimmed)) {
    if (/^\/api\//i.test(trimmed) && /(^|\/)\.\.?(\/|$)/.test(trimmed)) return null;
    return trimmed;
  }
  if (/^(javascript|vbscript|data):/i.test(trimmed)) {
    return null;
  }
  const filename = trimmed.split(/[/\\]/).pop();
  if (!filename || filename === '.' || filename === '..') return null;
  return `/api/uploads/${encodeURIComponent(filename)}`;
}
