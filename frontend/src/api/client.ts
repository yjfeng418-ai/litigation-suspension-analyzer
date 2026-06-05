import axios from 'axios';

const api = axios.create({
  baseURL: '/api',
  timeout: 600000,  // 10 minutes for large batch imports
});

export default api;
