"use client";

import { motion, useReducedMotion } from "motion/react";

import { MICRO_TRANSITION } from "@/lib/motion";
import { cn } from "@/lib/utils";

interface MotionCardProps {
  children: React.ReactNode;
  className?: string;
  interactive?: boolean;
}

export function MotionCard({
  children,
  className,
  interactive = true,
}: MotionCardProps) {
  const prefersReduced = useReducedMotion();

  return (
    <motion.div
      whileHover={interactive && !prefersReduced ? { y: -2 } : undefined}
      transition={MICRO_TRANSITION}
      className={cn(
        "rounded-xl border border-border bg-card text-card-foreground shadow-[var(--shadow-card)] transition-shadow hover:shadow-[var(--shadow-elevated)]",
        className,
      )}
    >
      {children}
    </motion.div>
  );
}
