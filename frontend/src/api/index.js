import axios from 'axios';
import { DAILY_EVENT } from '../utils/dailyHelpers';

const API = axios.create({
  baseURL: process.env.REACT_APP_API_URL ||
    (process.env.NODE_ENV === 'development' ? '' : 'https://something-p8bx.onrender.com'),
});

API.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

export const register = (username, email, password) =>
  API.post('/auth/register', { username, email, password });

export const login = (username, password) =>
  API.post('/auth/login', { username, password });

export const getMe = () => API.get('/auth/me');

export const analyzeGames = (chess_username, source = 'chesscom', max_games = 5) =>
  API.post('/analyze', { chess_username, source, max_games });

export const getUserStats = (username) =>
  API.get(`/user/${username}/stats`);

export const getUserGames = (username) =>
  API.get(`/user/${username}/games`);

export const getGameReport = (game_id) =>
  API.get(`/game/${game_id}`);

export const getShareStatus = (game_id) =>
  API.get('/share', { params: { game_id } });

export const shareGame = (game_id) =>
  API.post('/share', { game_id });

export const stopSharing = (token) =>
  API.delete(`/share/${encodeURIComponent(token)}`);

export const getSharedGame = (token) =>
  API.get(`/shared/${encodeURIComponent(token)}`);

export const getTrainingPuzzles = (chess_username) =>
  API.get(`/puzzles/training?chess_username=${chess_username}`);

// Tells the daily goal chip in the navbar to refresh after something it counts was saved
const notifyDaily = (res) => {
  try {
    window.dispatchEvent(new Event(DAILY_EVENT));
  } catch (e) {
    // nothing is listening, that is fine
  }
  return res;
};

export const submitAttempt = (puzzle_id, puzzle_source, solved) =>
  API.post('/puzzles/attempt', { puzzle_id, puzzle_source, solved }).then(notifyDaily);

export const getPuzzleStats = () =>
  API.get('/puzzles/stats');

export default API;

export const clearCache = (username) =>
  API.delete(`/user/${username}/cache`);

export const detectCheating = (chess_username, max_games = 5, source = 'chesscom') =>
  API.post('/detect', { chess_username, max_games, source });

export const verifyEmail = (token) =>
  API.post('/auth/verify-email', { token });

export const resendVerification = () =>
  API.post('/auth/resend-verification');

export const forgotPassword = (email) =>
  API.post('/auth/forgot-password', { email });

export const resetPassword = (token, password) =>
  API.post('/auth/reset-password', { token, password });

export const startDetection = (chess_username, max_games, source) =>
  API.post('/detect/start', { chess_username, max_games, source });

export const getDetectionStatus = (jobId) =>
  API.get(`/detect/status/${jobId}`);

export const getBoardSettings = () => API.get('/user/settings');

export const saveBoardSettings = (settings) => API.put('/user/settings', { settings });

export const getProgress = (username) =>
  API.get(`/user/${encodeURIComponent(username)}/progress`);

export const getRatings = (username) =>
  API.get(`/user/${encodeURIComponent(username)}/ratings`);

export const getOpeningExplorer = (fen, band) =>
  API.get('/openings/explore', { params: { fen, band } });
export const getOpeningReviews = (limit = 10) =>
  API.get('/openings/review/due', { params: { limit } });

export const recordOpeningReview = (fen, correct, line = '') =>
  API.post('/openings/review', { fen, correct, line }).then(notifyDaily);

export const getUserOpenings = (username) =>
  API.get(`/user/${username}/openings`);

export const getDailyGoal = (tz) => API.get('/daily', { params: { tz } });

export const saveDailyGoal = (goal, tz) => API.post('/daily/goal', { goal, tz });

export const getWeekly = (tz) => API.get('/weekly', { params: { tz } });

export const getPuzzleEval = (fen) => API.get('/puzzles/eval', { params: { fen } });

export const getEndgameProbe = (fen) => API.get('/endgames/probe', { params: { fen } });

export const getEndgameProgress = () => API.get('/endgames/progress');

export const saveEndgameResult = (lesson, mistakes) => API.post('/endgames/progress', { lesson, mistakes });
