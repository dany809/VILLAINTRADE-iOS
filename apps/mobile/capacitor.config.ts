import type { CapacitorConfig } from '@capacitor/cli';
const config:CapacitorConfig={appId:'com.villaintrade.mobile',appName:'VILLAINTRADE MOBILE',webDir:'dist',server:{iosScheme:'capacitor',hostname:'localhost'},ios:{contentInset:'automatic',backgroundColor:'#080c13'},plugins:{PushNotifications:{presentationOptions:['badge','sound','alert']},LocalNotifications:{smallIcon:'ic_stat_villaintrade',iconColor:'#73dec8'}}};
export default config;
