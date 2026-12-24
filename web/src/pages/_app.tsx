import type { AppProps } from 'next/app';
import Head from 'next/head';
import {ConfigProvider} from 'antd';
import zhCN from 'antd/lib/locale/zh_CN';
import '../../public/classic.css';
import 'reactflow/dist/style.css';
import 'react-grid-layout/css/styles.css';
import 'react-resizable/css/styles.css';
import '../styles/context.css';
import '../styles/home.css';
import '../styles/modeling.css';
import '../styles/data-setup.css';
import '../styles/cloud-parity.css';
import '../styles/workspace-create.css';
import '../styles/theme.css';
export default function App({Component,pageProps}:AppProps){return <><Head><title>Wren Context · 数据工作台</title></Head><ConfigProvider locale={zhCN} autoInsertSpaceInButton={false}><Component {...pageProps}/></ConfigProvider></>}
