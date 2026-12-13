import React from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import DailyGoal from './DailyGoal';
import './Navbar.css';

export default function Navbar() {
  const { user, logoutUser } = useAuth();
  const navigate = useNavigate();

  const handleLogout = () => {
    logoutUser();
    navigate('/login');
  };

  return (
    <nav className="navbar">
      <div className="navbar-brand">
        <Link to="/">♟ Chesslytic</Link>
      </div>
      <div className="navbar-links">
        {user ? (
          <>
            <Link to="/">Dashboard</Link>
            <Link to="/puzzles">Puzzles</Link>
            <Link to="/openings">Openings</Link>
            <Link to="/my-openings">My Openings</Link>
            <Link to="/weekly">Weekly</Link>
            <Link to="/detect">Cheat Detection</Link>
            <Link to="/settings">Settings</Link>
            <DailyGoal />
            <span className="navbar-user">{user.username}</span>
            <button className="btn btn-ghost" onClick={handleLogout}>Logout</button>
          </>
        ) : (
          <>
            <Link to="/login">Login</Link>
            <Link to="/register">Register</Link>
          </>
        )}
      </div>
    </nav>
  );
}
