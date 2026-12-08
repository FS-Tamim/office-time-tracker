// The background task must be defined before the app starts,
// so the tracking module is imported first.
import './src/tracking';
import { registerRootComponent } from 'expo';
import App from './App';

registerRootComponent(App);
