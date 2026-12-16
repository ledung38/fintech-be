import { EntityNameConst } from 'src/constant/entity-name';
import {
  ExecutionModeEnum,
  MarketModeEnum,
  OrderSideEnum,
  OrderStatusEnum,
  OrderTypeEnum,
  PositionSideEnum,
} from 'src/constant/trading.enum';
import { Column, Entity, Index, JoinColumn, ManyToOne } from 'typeorm';
import { Admin } from './admin.entity';
import { AbstractTimeEntity } from './entity.interface';

@Entity(EntityNameConst.ORDER)
@Index(['idempotencyKey'], { unique: true })
@Index(['userId', 'status', 'createdAt'])
@Index(['symbol', 'status'])
@Index(['botId', 'createdAt'])
export class Order extends AbstractTimeEntity {
  @Column({ name: 'user_id', type: 'int' })
  userId: number;

  @Column({ name: 'idempotency_key', type: 'varchar', length: 64 })
  idempotencyKey: string;

  @Column({ name: 'symbol', type: 'varchar', length: 20 })
  symbol: string;

  @Column({
    name: 'side',
    type: 'enum',
    enum: OrderSideEnum,
  })
  side: OrderSideEnum;

  @Column({
    name: 'type',
    type: 'enum',
    enum: OrderTypeEnum,
  })
  type: OrderTypeEnum;

  @Column({
    name: 'price',
    type: 'numeric',
    precision: 28,
    scale: 8,
  })
  price: string;

  @Column({
    name: 'quantity',
    type: 'numeric',
    precision: 28,
    scale: 8,
  })
  quantity: string;

  @Column({
    name: 'filled_quantity',
    type: 'numeric',
    precision: 28,
    scale: 8,
    default: '0.00000000',
  })
  filledQuantity: string;

  @Column({
    name: 'locked_currency',
    type: 'varchar',
    length: 20,
  })
  lockedCurrency: string;

  @Column({
    name: 'locked_amount',
    type: 'numeric',
    precision: 28,
    scale: 8,
    default: '0.00000000',
  })
  lockedAmount: string;

  @Column({
    name: 'market_mode',
    type: 'varchar',
    length: 16,
    default: MarketModeEnum.SPOT,
  })
  marketMode: MarketModeEnum;

  @Column({
    name: 'position_side',
    type: 'varchar',
    length: 10,
    nullable: true,
  })
  positionSide: PositionSideEnum | null;

  @Column({
    name: 'leverage',
    type: 'smallint',
    default: 1,
  })
  leverage: number;

  @Column({
    name: 'reduce_only',
    type: 'boolean',
    default: false,
  })
  reduceOnly: boolean;

  @Column({
    name: 'execution_mode',
    type: 'varchar',
    length: 24,
    default: ExecutionModeEnum.PAPER,
  })
  executionMode: ExecutionModeEnum;

  @Column({ name: 'credential_id', type: 'int', nullable: true })
  credentialId: number | null;

  @Column({ name: 'bot_id', type: 'int', nullable: true })
  botId: number | null;

  @Column({
    name: 'exchange_order_id',
    type: 'varchar',
    length: 64,
    nullable: true,
  })
  exchangeOrderId: string | null;

  @Column({
    name: 'exchange_client_order_id',
    type: 'varchar',
    length: 64,
    nullable: true,
  })
  exchangeClientOrderId: string | null;

  @Column({
    name: 'average_fill_price',
    type: 'numeric',
    precision: 28,
    scale: 8,
    nullable: true,
  })
  averageFillPrice: string | null;

  @Column({
    name: 'status',
    type: 'enum',
    enum: OrderStatusEnum,
    default: OrderStatusEnum.QUEUED,
  })
  status: OrderStatusEnum;

  @Column({ name: 'reject_reason', type: 'varchar', length: 255, nullable: true })
  rejectReason: string | null;

  @ManyToOne(() => Admin, { onDelete: 'CASCADE' })
  @JoinColumn({ name: 'user_id' })
  user: Admin;
}
