/**
 * For scrolling from code: smooth, unless the person asks for less motion. CSS rules don't
 * reach a `behavior` passed to scrollTo or scrollIntoView, so it is asked here.
 */
export function scrollBehavior(): ScrollBehavior {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
}
