import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { MobileNav } from './MobileNav';

describe('MobileNav', () => {
  it('renders hamburger button', () => {
    render(<MobileNav />);
    expect(screen.getByRole('button', { name: /menü/i })).toBeInTheDocument();
  });

  it('opens drawer on hamburger click', () => {
    render(<MobileNav />);
    fireEvent.click(screen.getByRole('button', { name: /menü/i }));
    expect(screen.getByRole('navigation')).toBeInTheDocument();
    expect(screen.getByText('Glossar')).toBeInTheDocument();
    expect(screen.queryByText('Preise')).not.toBeInTheDocument();
    expect(screen.getByText('Über uns')).toBeInTheDocument();
    expect(screen.getByText('Kontakt')).toBeInTheDocument();
  });

  it('renders CTA button in drawer', () => {
    render(<MobileNav />);
    fireEvent.click(screen.getByRole('button', { name: /menü/i }));
    expect(screen.getByText('Vorführung vereinbaren')).toBeInTheDocument();
  });
});
