import type { Transition, Variants } from "motion/react";

export const BRIEFREADY_EASE = [0.22, 1, 0.36, 1] as const;

export const MICRO_TRANSITION: Transition = {
  duration: 0.18,
  ease: BRIEFREADY_EASE,
};

export const PAGE_TRANSITION: Transition = {
  duration: 0.42,
  ease: BRIEFREADY_EASE,
};

export const fadeUpVariants: Variants = {
  hidden: { opacity: 0, y: 12 },
  visible: {
    opacity: 1,
    y: 0,
    transition: PAGE_TRANSITION,
  },
};
