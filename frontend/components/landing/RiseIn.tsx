"use client";

/**
 * Lets a heading or a text rise in once, when it is scrolled to. What is already on screen when
 * the page opens stays as it is, and so does everything for people who ask for less motion.
 */

import { useEffect, useRef, useState, type ReactNode } from "react";

type Props = { children: ReactNode; /** In ms, to let lines follow each other. */ delay?: number; className?: string };

export default function RiseIn({ children, delay = 0, className = "" }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"still" | "waiting" | "shown">("still");

  useEffect(() => {
    const element = box.current!;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    if (element.getBoundingClientRect().top < window.innerHeight) return;
    setState("waiting");
    const watch = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        setState("shown");
        watch.disconnect();
      },
      { threshold: 0.25 },
    );
    watch.observe(element);
    return () => watch.disconnect();
  }, []);

  const look = { still: "", waiting: "translate-y-8 opacity-0", shown: "transition-[opacity,transform] duration-700 ease-out" }[state];
  return (
    <div ref={box} className={`${look} ${className}`} style={state === "shown" ? { transitionDelay: `${delay}ms` } : undefined}>
      {children}
    </div>
  );
}
