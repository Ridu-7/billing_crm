package com.vbill.backend.model;

import jakarta.persistence.*;
import lombok.Data;

@Entity
@Data
public class Product {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private String sku;
    private String name;
    private Double basePrice;
    
    // Tax classification, e.g., 5, 12, 18, 28
    private Double gstPercentage;
    private String category;
    private String unit; // kg, piece, packet
}
