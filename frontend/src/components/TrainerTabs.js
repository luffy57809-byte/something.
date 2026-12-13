import React from 'react';
import { NavLink } from 'react-router-dom';
import './TrainerTabs.css';

// The switch between the two trainers. It sits at the top of each trainer's start page.
export default function TrainerTabs() {
  const cls = ({ isActive }) => `tab ${isActive ? 'active' : ''}`;
  return (
    <nav className="puzzle-tabs trainer-tabs" aria-label="Trainers">
      <NavLink to="/openings" className={cls}>Openings</NavLink>
      <NavLink to="/endgames" className={cls}>Endgames</NavLink>
    </nav>
  );
}
