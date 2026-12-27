"use client";

/** A part of a page that breaks shows a message in its place; the rest of the page stays. */

import { Component } from "react";

import Callout from "@/components/ui/Callout";

export default class SectionBoundary extends Component<
  { what: string; children: React.ReactNode },
  { broken: boolean }
> {
  state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  render() {
    if (this.state.broken)
      return <Callout tone="error">Could not show {this.props.what}. Reload the page to try again.</Callout>;
    return this.props.children;
  }
}
