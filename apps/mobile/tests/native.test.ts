import {beforeEach,describe,expect,it,vi} from 'vitest';
const bridge=vi.hoisted(()=>({configure:vi.fn(),saveSession:vi.fn(),unlock:vi.fn(),clearSession:vi.fn(),biometricStatus:vi.fn()}));
vi.mock('@capacitor/core',()=>({Capacitor:{isNativePlatform:()=>true},registerPlugin:()=>bridge}));
vi.mock('@capacitor/app',()=>({App:{addListener:vi.fn()}}));
vi.mock('@capacitor/local-notifications',()=>({LocalNotifications:{}}));
import {secure} from '../src/native';
beforeEach(()=>{vi.clearAllMocks();localStorage.clear();bridge.configure.mockResolvedValue({});bridge.saveSession.mockResolvedValue({});bridge.unlock.mockResolvedValue({token:'opaque-native-session',expiresAt:999});bridge.biometricStatus.mockResolvedValue({available:false});});
describe('native session policy',()=>{
 it('never downgrades requested biometric protection when hardware is unavailable',async()=>{await secure.save('https://pc.example','opaque-native-session',999);expect(bridge.saveSession).toHaveBeenCalledWith({origin:'https://pc.example',token:'opaque-native-session',expiresAt:999,biometric:true});expect(bridge.biometricStatus).not.toHaveBeenCalled();});
 it('surfaces native biometric save failure without an unprotected retry',async()=>{bridge.saveSession.mockRejectedValue(new Error('BIOMETRIC_UNAVAILABLE'));await expect(secure.save('https://pc.example','opaque-native-session',999)).rejects.toThrow('BIOMETRIC_UNAVAILABLE');expect(bridge.saveSession).toHaveBeenCalledOnce();});
 it('honors explicit device-only Keychain without biometrics',async()=>{localStorage.setItem('vt.mobile.biometric','false');await secure.save('https://pc.example','opaque-native-session',999);expect(bridge.saveSession.mock.calls[0][0].biometric).toBe(false);});
 it('configures origin before retrieving a session on a fresh native launch',async()=>{const result=await secure.unlock('https://pc.example');expect(result.token).toBe('opaque-native-session');expect(bridge.configure).toHaveBeenCalledWith({origin:'https://pc.example'});expect(bridge.configure.mock.invocationCallOrder[0]).toBeLessThan(bridge.unlock.mock.invocationCallOrder[0]);});
});
