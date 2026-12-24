import {BankOutlined,ShopOutlined,SettingOutlined,SwapOutlined,TeamOutlined} from '@ant-design/icons';

export const samples=[
  {id:'ecommerce',questions:["订单数最多的前 3 个城市是哪些？", "各城市顾客所下订单的评论平均分数是多少？", "各州顾客支付的总金额是多少？"],
    label:'电子商务',description:'10 万条巴西 Olist 订单',Icon:ShopOutlined,
    detail:'巴西 Olist 电子商务数据包含订单、客户、商品和卖家等 9 个模型。可分析订单金额、交付时间与评价。',
    url:'https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce'},
  {id:'credit-card',questions:["各卡品牌的平均交易金额是多少？", "不同交易方式的欺诈率分别是多少？仅统计已标注交易。", "交易笔数最多的商户类别有哪些？"],
    label:'信用卡交易',description:'交易、客户、卡片',Icon:SwapOutlined,
    detail:'交易记录关联用户、银行卡、商户类别和欺诈标签。只有部分交易有标签，缺失标签表示未知。金额和信用额度以美元计。示例中已移除卡号、安全码、地址和经纬度。',
    url:'https://www.kaggle.com/datasets/computingvictor/transactions-fraud-datasets/data'},
  {id:'hotel-reviews',questions:["各年份有多少条评价？", "平均综合评分最高的 5 家酒店是哪些？", "不同旅客类型的平均性价比评分是多少？"],
    label:'酒店评分',description:'酒店、用户、评价',Icon:BankOutlined,
    detail:'评价通过用户编号和酒店编号关联用户与酒店，可比较不同城市、星级和旅客类型的总体评分与各项评分。',
    url:'https://www.kaggle.com/datasets/alperenmyung/international-hotel-booking-analytics/data?select=hotels.csv'},
  {id:'human-resources',questions:["各部门当前有多少员工？", "各年份的入职人数是多少？", "不同职称的当前平均薪资是多少？"],
    label:'人力资源',description:'员工、薪资、部门',Icon:TeamOutlined,
    detail:'MySQL Employees 样例包含员工、部门、部门任职、部门经理、职称与薪资历史。结束日期 9999-01-01 表示在样例记录截止时仍有效。',
    url:'https://dev.mysql.com/doc/employee/en/employees-installation.html'},
  {id:'supply-chain',questions:["各供应商的单位生产成本是多少？", "各检验状态的平均缺陷率如何？", "哪些运输方式在 Route A 的平均运费低于 Route B？"],
    label:'供应链',description:'成本、交付周期、运输、销售',Icon:SettingOutlined,
    detail:'销售按 SKU 关联产品、运输和生产数据，并关联供应商与客户群体。原始数据按 SKU 汇总，客户模型表示人群类别。',
    url:'https://www.kaggle.com/datasets/harshsingh2209/supply-chain-analysis'},
] as const;
export type SampleId=typeof samples[number]['id'];
