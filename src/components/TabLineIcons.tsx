import React from 'react';

interface TabIconProps {
  className?: string;
}

/**
 * Лаконичные геометрические пиктограммы из линий (полосок) и точек
 * в стиле логотипа портала.
 */
export const DashboardLineIcon: React.FC<TabIconProps> = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 20 20" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <rect x="3" y="3" width="6" height="6" rx="1.5" stroke="currentColor" strokeWidth="1.6" />
    <circle cx="6" cy="6" r="1.2" fill="currentColor" />
    <rect x="11" y="3" width="6" height="6" rx="1.5" stroke="currentColor" strokeWidth="1.6" />
    <circle cx="14" cy="6" r="1.2" fill="currentColor" />
    <rect x="3" y="11" width="6" height="6" rx="1.5" stroke="currentColor" strokeWidth="1.6" />
    <circle cx="6" cy="14" r="1.2" fill="currentColor" />
    <rect x="11" y="11" width="6" height="6" rx="1.5" stroke="currentColor" strokeWidth="1.6" />
    <line x1="12.5" y1="14" x2="15.5" y2="14" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
  </svg>
);

export const RegistryLineIcon: React.FC<TabIconProps> = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 20 20" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <circle cx="4" cy="5.5" r="1.4" fill="currentColor" />
    <line x1="7.5" y1="5.5" x2="17" y2="5.5" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" />
    <circle cx="4" cy="10" r="1.4" fill="currentColor" />
    <line x1="7.5" y1="10" x2="17" y2="10" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" />
    <circle cx="4" cy="14.5" r="1.4" fill="currentColor" />
    <line x1="7.5" y1="14.5" x2="14" y2="14.5" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" />
  </svg>
);

export const AnalyticsLineIcon: React.FC<TabIconProps> = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 20 20" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <line x1="3" y1="16.5" x2="17" y2="16.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <line x1="5.5" y1="16.5" x2="5.5" y2="11" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" />
    <circle cx="5.5" cy="8.5" r="1.4" fill="currentColor" />
    <line x1="10" y1="16.5" x2="10" y2="7.5" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" />
    <circle cx="10" cy="5" r="1.4" fill="currentColor" />
    <line x1="14.5" y1="16.5" x2="14.5" y2="9.5" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" />
    <circle cx="14.5" cy="7" r="1.4" fill="currentColor" />
  </svg>
);

export const LimitsLineIcon: React.FC<TabIconProps> = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 20 20" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <line x1="3" y1="5.5" x2="17" y2="5.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <circle cx="7.5" cy="5.5" r="2" fill="currentColor" />
    <line x1="3" y1="10" x2="17" y2="10" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <circle cx="13.5" cy="10" r="2" fill="currentColor" />
    <line x1="3" y1="14.5" x2="17" y2="14.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <circle cx="9.5" cy="14.5" r="2" fill="currentColor" />
  </svg>
);

export const DiskLineIcon: React.FC<TabIconProps> = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 20 20" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <path d="M3.5 11.5H16.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <path d="M5 15H15" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <path d="M5 11.5L7.2 5.5H12.8L15 11.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
    <circle cx="13" cy="13.3" r="1.2" fill="currentColor" />
    <circle cx="6.5" cy="13.3" r="1.2" fill="currentColor" />
  </svg>
);

export const CriteriaLineIcon: React.FC<TabIconProps> = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 20 20" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <path d="M3.5 5.5L5 7L7.5 4.2" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
    <line x1="10" y1="5.8" x2="16.8" y2="5.8" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <circle cx="5.2" cy="10.5" r="1.35" fill="currentColor" />
    <line x1="10" y1="10.5" x2="16.8" y2="10.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <circle cx="5.2" cy="15" r="1.35" fill="currentColor" />
    <line x1="10" y1="15" x2="14.5" y2="15" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
  </svg>
);

export const PromptLineIcon: React.FC<TabIconProps> = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 20 20" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <line x1="3.5" y1="5" x2="13.5" y2="5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <line x1="3.5" y1="9.5" x2="16.5" y2="9.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <line x1="3.5" y1="14" x2="11" y2="14" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <circle cx="16" cy="5" r="1.35" fill="currentColor" />
    <circle cx="14.5" cy="14" r="1.35" fill="currentColor" />
  </svg>
);

export const CriteriaManagerLineIcon: React.FC<TabIconProps> = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 20 20" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <line x1="6" y1="3.5" x2="6" y2="16.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <circle cx="6" cy="7" r="2" fill="currentColor" />
    <line x1="10" y1="5.5" x2="17" y2="5.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <line x1="14" y1="8.5" x2="14" y2="16.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <circle cx="14" cy="12.5" r="2" fill="currentColor" />
    <line x1="9.5" y1="14.5" x2="17" y2="14.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
  </svg>
);

export const CuratorsLineIcon: React.FC<TabIconProps> = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 20 20" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <circle cx="10" cy="4.8" r="1.7" fill="currentColor" />
    <line x1="10" y1="7.5" x2="10" y2="10.5" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" />
    <line x1="5" y1="10.5" x2="15" y2="10.5" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" />
    <circle cx="5" cy="14.8" r="1.6" fill="currentColor" />
    <circle cx="15" cy="14.8" r="1.6" fill="currentColor" />
    <line x1="5" y1="10.5" x2="5" y2="12.5" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" />
    <line x1="15" y1="10.5" x2="15" y2="12.5" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" />
  </svg>
);

export const AuditLineIcon: React.FC<TabIconProps> = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 20 20" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <line x1="5.5" y1="4" x2="5.5" y2="16" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" />
    <circle cx="5.5" cy="5.2" r="1.6" fill="currentColor" />
    <line x1="9" y1="5.2" x2="16.5" y2="5.2" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <circle cx="5.5" cy="10" r="1.6" fill="currentColor" />
    <line x1="9" y1="10" x2="15" y2="10" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    <circle cx="5.5" cy="14.8" r="1.6" fill="currentColor" />
    <line x1="9" y1="14.8" x2="16.5" y2="14.8" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
  </svg>
);
